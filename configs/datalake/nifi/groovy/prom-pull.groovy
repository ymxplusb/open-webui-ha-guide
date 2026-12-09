// lake-security-v1 :: prom-pull (OP #1065). ExecuteGroovyScript, all nodes (input only ever exists on the primary: the tick is primary-only), 1 task.
// Inputs: trigger FlowFiles (GenerateFlowFile every 300 s) and Kafka ACKs (PublishKafka 'success', lake.kind=page).
// Exact 5-minute samples: one Prometheus INSTANT query per allowlisted metric at every 5-minute boundary after the
// watermark (max 12 boundaries = 1 h catch-up per poll). Identity labels are NOT copied: client series get a pseudonymous
// target = 'c-' + first 16 hex of HMAC-SHA256(salt, mac); device series keep the device name ('d-' + name).
// Output record = {sample_id,timestamp,metric,value,site_name,target,job,unit} (matches jolt/unpoller-sample.json).
// The watermark (cluster state) advances only after Kafka acked every page; un-acked windows are re-pulled after 10 min.
// Dynamic properties: metrics_salt (SENSITIVE, = parameter METRICS_SALT); CTL.ssl -> SSL context service (int-EXAMPLE-CA).
import groovy.json.JsonOutput
import groovy.json.JsonSlurper
import java.security.MessageDigest
import java.time.Instant
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import javax.net.ssl.HttpsURLConnection
import org.apache.nifi.components.state.Scope
import org.apache.nifi.processor.io.OutputStreamCallback

final String PROM = 'https://prom.int.example.internal'
final long STEP = 300_000L, LAG = 30_000L, PEND_TIMEOUT_MS = 600_000L
final int MAX_BOUNDS = 12
final Map<String, List<String>> METRICS = [
    'unpoller_client_receive_rate_bytes'   : ['bytes/s', 'client'],
    'unpoller_client_transmit_rate_bytes'  : ['bytes/s', 'client'],
    'unpoller_client_radio_signal_db'      : ['dB', 'client'],
    'unpoller_device_cpu_utilization_ratio': ['ratio', 'device']]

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
String pend = st['pend']
if (pend) {
    def p = pend.tokenize('|')            // wid|latest|pages|created
    long acked = (st['acked.' + p[0]] ?: '0') as long
    if (acked >= (p[2] as long)) {
        st['wm'] = p[1]; st.remove('pend'); st.remove('acked.' + p[0])
    } else if (now - (p[3] as long) > PEND_TIMEOUT_MS) {
        log.warn("lake prom-pull: window ${p[0]} acked ${acked}/${p[2]} after 10 min - re-pulling it")
        st.remove('pend'); st.remove('acked.' + p[0])
    } else {
        sm.setState(st, Scope.CLUSTER); return
    }
}
if (!poll) { sm.setState(st, Scope.CLUSTER); return }
long latest = ((long) ((now - LAG) / STEP)) * STEP
long wm = st['wm'] ? (st['wm'] as long) : (latest - STEP)
List<Long> bounds = []
for (long b = wm + STEP; b <= latest && bounds.size() < MAX_BOUNDS; b += STEP) bounds << b
if (bounds.isEmpty()) { sm.setState(st, Scope.CLUSTER); return }
long last = bounds[-1]
def sslCtx = CTL.ssl.createContext()
Mac mac = Mac.getInstance('HmacSHA256'); mac.init(new SecretKeySpec(metrics_salt.value.getBytes('UTF-8'), 'HmacSHA256'))
def pseud = { String s -> mac.doFinal(s.getBytes('UTF-8')).encodeHex().toString().substring(0, 16) }
def sha = { String s -> MessageDigest.getInstance('SHA-256').digest(s.getBytes('UTF-8')).encodeHex().toString().substring(0, 32) }
def iso = { long ms -> Instant.ofEpochMilli(ms).toString() }
String wid = 'prom-' + last
List outs = []; String err = null
METRICS.each { metric, meta ->
    if (err) return
    String unit = meta[0], kind = meta[1]
    StringBuilder sb = new StringBuilder(); int n = 0
    bounds.each { long b ->
        if (err) return
        String q = 'query=' + URLEncoder.encode(metric, 'UTF-8') + '&time=' + (b / 1000L)
        HttpsURLConnection c = (HttpsURLConnection) new URL(PROM + '/api/v1/query?' + q).openConnection()
        c.setSSLSocketFactory(sslCtx.socketFactory); c.connectTimeout = 10000; c.readTimeout = 60000
        c.setRequestProperty('Accept', 'application/json')
        int code
        try { code = c.responseCode } catch (Exception e) { err = 'connect: ' + e.class.simpleName; return }
        if (code != 200) { err = "HTTP ${code} for ${metric}@${iso(b)}"; return }
        def resp = new JsonSlurper().parse(c.inputStream)
        if (resp.status != 'success') { err = "status ${resp.status} for ${metric}"; return }
        (resp.data?.result ?: []).each { r ->
            Map lab = r.metric ?: [:]
            double v
            try { v = (r.value[1] as String) as double } catch (Exception e) { return }
            if (Double.isNaN(v) || Double.isInfinite(v)) return
            String target = kind == 'client' ? ('c-' + pseud((lab.mac ?: lab.name ?: '') as String)) : ('d-' + (lab.name ?: 'unknown'))
            Map rec = [sample_id: sha(metric + '|' + target + '|' + b), timestamp: iso(b), metric: metric, value: v,
                       site_name: (lab.site_name ?: 'unknown'), target: target, job: (lab.job ?: 'unifipoller'), unit: unit]
            sb.append(JsonOutput.toJson(rec)).append('\n'); n++
        }
    }
    if (!err && n > 0) {
        def out = session.create()
        String body = sb.toString()
        out = session.write(out, { os -> os.write(body.getBytes('UTF-8')) } as OutputStreamCallback)
        out = session.putAllAttributes(out, ['lake.kind': 'page', 'lake.window_id': wid, 'lake.metric': metric,
            'lake.records': String.valueOf(n), 'lake.window': iso(bounds[0]) + '..' + iso(last)])
        outs << out
    }
}
if (err) {
    outs.each { session.remove(it) }   // watermark stays; same boundaries retried next poll. Bulletin, not a HOLD item.
    log.error("lake prom-pull: ${iso(bounds[0])}..${iso(last)}: ${err} - will retry")
} else {
    outs.each { session.transfer(it, REL_SUCCESS) }
    if (outs.isEmpty()) st['wm'] = String.valueOf(last)
    else st['pend'] = [wid, String.valueOf(last), String.valueOf(outs.size()), String.valueOf(now)].join('|')
}
sm.setState(st, Scope.CLUSTER)
