// lake-security-v1 :: graylog-pull (OP #1065; OP #1084: optional per-stream query, CoT excluded from Ubuntu Stream). ExecuteGroovyScript, all nodes (input only ever exists on the primary: the tick is primary-only), 1 task.
// Inputs: trigger FlowFiles from GenerateFlowFile (every 60 s) and Kafka ACKs (PublishKafka 'success', lake.kind=page).
// Per stream: fixed contiguous window [watermark, now-90s), max 10 min per poll, paged via the universal absolute search
// (full message documents, all fields), sorted by timestamp. A window's pages are released ONLY if every page was fetched;
// otherwise all of them are discarded and the same window is retried next poll. The watermark (cluster state, survives a
// primary change) advances ONLY after Kafka acked every page of the window; an un-acked window is re-pulled after 10 min
// (at-least-once; event_id = graylog-<gl2_message_id> is stable for de-duplication).
// Dynamic properties: graylog_token (SENSITIVE, = parameter GRAYLOG_API_TOKEN); CTL.ssl -> SSL context service (int-EXAMPLE-CA).
import groovy.json.JsonOutput
import groovy.json.JsonSlurper
import java.security.MessageDigest
import java.time.Instant
import javax.net.ssl.HttpsURLConnection
import org.apache.nifi.components.state.Scope
import org.apache.nifi.processor.io.OutputStreamCallback

final String BASE = 'https://graylog.int.example.internal'
final long LAG_MS = 90_000L, FIRST_MS = 120_000L, MAX_WINDOW_MS = 600_000L, PEND_TIMEOUT_MS = 600_000L
final int PAGE = 500, MAX_OFFSET = 9500
final Map<String, List<String>> STREAMS = [
    '67f497e1b18670028e430667': ['Windows Stream', 'events'],
    '67f49ceeb18670028e433eab': ['Ubuntu Stream', 'events', 'NOT application_name:CoT'],   // OP #1084: CoT lives in tak.cot_events
    '67f4a24fb18670028e436a8c': ['Unifi Steam', 'events'],
    '69e590a5288573c4bfafbc35': ['UDM NETFLOW STREAM', 'flows']]

def ffs = session.get(500)
if (!ffs) return
def sm = context.stateManager
Map<String, String> st = new HashMap<String, String>(sm.getState(Scope.CLUSTER).toMap())
boolean poll = false
ffs.each { ff ->
    if (ff.getAttribute('lake.kind') == 'page') {
        String k = 'acked.' + ff.getAttribute('lake.window_id')
        st[k] = String.valueOf(((st[k] ?: '0') as long) + 1)
    } else {
        poll = true
    }
    session.remove(ff)
}
long now = System.currentTimeMillis()
def sslCtx = CTL.ssl.createContext()
String auth = 'Basic ' + Base64.encoder.encodeToString((graylog_token.value + ':token').getBytes('UTF-8'))
def iso = { long ms -> Instant.ofEpochMilli(ms).toString() }
def sha = { String s -> MessageDigest.getInstance('SHA-256').digest(s.getBytes('UTF-8')).encodeHex().toString() }
def enc = { String s -> URLEncoder.encode(s, 'UTF-8') }
def fail = { String reason, String detail, Map attrs ->
    def f = session.create()
    f = session.write(f, { os -> os.write(detail.getBytes('UTF-8')) } as OutputStreamCallback)
    f = session.putAllAttributes(f, attrs + ['lake.reason': reason])
    session.transfer(f, REL_FAILURE)
}

STREAMS.each { sid, meta ->
    String title = meta[0], target = meta[1]
    String pend = st['pend.' + sid]
    if (pend) {
        def p = pend.tokenize('|')        // wid|end|pages|created
        long acked = (st['acked.' + p[0]] ?: '0') as long
        if (acked >= (p[2] as long)) {
            st['wm.' + sid] = p[1]; st.remove('pend.' + sid); st.remove('acked.' + p[0])
        } else if (now - (p[3] as long) > PEND_TIMEOUT_MS) {
            log.warn("lake graylog-pull: window ${p[0]} acked ${acked}/${p[2]} after 10 min - re-pulling it")
            st.remove('pend.' + sid); st.remove('acked.' + p[0])
        } else {
            return
        }
    }
    if (!poll) return
    long start = st['wm.' + sid] ? (st['wm.' + sid] as long) : (now - LAG_MS - FIRST_MS)
    long end = Math.min(now - LAG_MS, start + MAX_WINDOW_MS)
    if (end <= start) return
    String wid = sid + '-' + end
    List outs = []; List<String> bad = []; int offset = 0; String err = null
    while (true) {
        String q = 'query=' + enc(meta.size() > 2 ? meta[2] : '*') + '&from=' + enc(iso(start)) + '&to=' + enc(iso(end)) + '&limit=' + PAGE +
                   '&offset=' + offset + '&filter=' + enc('streams:' + sid) + '&sort=' + enc('timestamp:asc')
        HttpsURLConnection c = (HttpsURLConnection) new URL(BASE + '/api/search/universal/absolute?' + q).openConnection()
        c.setSSLSocketFactory(sslCtx.socketFactory); c.connectTimeout = 10000; c.readTimeout = 60000
        c.setRequestProperty('Authorization', auth); c.setRequestProperty('Accept', 'application/json')
        c.setRequestProperty('X-Requested-By', 'nifi-lake')
        int code
        try { code = c.responseCode } catch (Exception e) { err = 'connect: ' + e.class.simpleName; break }
        if (code != 200) { err = "HTTP ${code} at offset ${offset}"; break }
        def resp = new JsonSlurper().parse(c.inputStream)
        def msgs = resp.messages ?: []
        StringBuilder sb = new StringBuilder(); int n = 0
        msgs.each { m ->
            Map rec = new LinkedHashMap(m.message ?: [:])
            rec.remove('streams')
            String mid = rec['gl2_message_id'] ?: rec['_id']
            rec['event_id'] = mid ? ('graylog-' + mid) : ('graylog-' + sha(sid + '|' + rec['timestamp'] + '|' + rec['source'] + '|' + rec['message']))
            rec['stream'] = title; rec['stream_id'] = sid; rec['site'] = 'example'
            if (target == 'flows') {
                if (rec['nf_bytes'] == null) { bad << JsonOutput.toJson(rec); return }   // never fabricate a byte count
                rec['src_addr'] = rec['nf_src_address']; rec['dst_addr'] = rec['nf_dst_address']
                rec['src_port'] = rec['nf_src_port']; rec['dst_port'] = rec['nf_dst_port']
                rec['protocol'] = rec['nf_proto_name'] ?: rec['nf_proto']
                rec['bytes'] = rec['nf_bytes']; rec['packets'] = rec['nf_pkts']
            }
            sb.append(JsonOutput.toJson(rec)).append('\n'); n++
        }
        if (n > 0) {
            def out = session.create()
            String body = sb.toString()
            out = session.write(out, { os -> os.write(body.getBytes('UTF-8')) } as OutputStreamCallback)
            out = session.putAllAttributes(out, ['lake.kind': 'page', 'lake.window_id': wid, 'lake.stream_id': sid,
                'lake.stream': title, 'lake.target': target, 'lake.records': String.valueOf(n),
                'lake.window': iso(start) + '..' + iso(end), 'lake.offset': String.valueOf(offset)])
            outs << out
        }
        if (msgs.size() < PAGE) break
        offset += msgs.size()
        if (offset > MAX_OFFSET) { err = "window has more than ${MAX_OFFSET} results; shorten MAX_WINDOW_MS"; break }
    }
    if (err) {
        outs.each { session.remove(it) }   // all-or-nothing: the watermark stays, the same window is retried next poll
        // A pull error is transient and self-healing, so it is a bulletin, not a HOLD FlowFile (a HOLD item would page after
        // the fault had already cleared). A persistent fault shows as a stalled topic (Grafana: lake source topic not growing).
        log.error("lake graylog-pull: ${title} window ${iso(start)}..${iso(end)}: ${err} - will retry")
        return
    }
    if (bad) fail('netflow_missing_bytes', bad.join('\n') + '\n', ['lake.stream': title, 'lake.records': String.valueOf(bad.size())])
    outs.each { session.transfer(it, REL_SUCCESS) }
    if (outs.isEmpty()) st['wm.' + sid] = String.valueOf(end)
    else st['pend.' + sid] = [wid, String.valueOf(end), String.valueOf(outs.size()), String.valueOf(now)].join('|')
}
sm.setState(st, Scope.CLUSTER)
