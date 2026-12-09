"""title: Systems Admin
description: SSH diagnostics for ollama1, SonarQube, and Graylog. Staged file transfer is available on ollama1.
"""
import json
import socket

SOCKET = "/app/backend/data/ops-socket/broker.sock"

def request(action, host, **args):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(50)
            client.connect(SOCKET)
            client.sendall((json.dumps({"action": action, "host": host, **args}) + "\n").encode())
            with client.makefile("rb") as response:
                return json.loads(response.readline(131072))
    except (OSError, ValueError) as error:
        return {"error": str(error)}

class Tools:
    def ssh_list_directory(self, path: str = "/srv/openwebui-workspace/incoming", host: str = "ollama1") -> dict:
        """List dir. Graylog: /opt,/usr,/var. Sonar: /opt/sonarqube/logs. Local: workspace,/var/log."""
        return request("list", host, path=path)

    def ssh_run_diagnostic(self, check: str, host: str = "ollama1") -> dict:
        """Run uptime, disk, memory, or processes on ollama1. SonarQube supports uptime. On graylog.int.example.internal use uptime or health, which checks the Graylog HTTPS readiness endpoint."""
        return request("diagnostic", host, check=check)

    def ssh_service_status(self, service: str, host: str = "ollama1") -> dict:
        """Check service status. Use service=graylog-server and host=graylog.int.example.internal for Graylog, or service=sonarqube and host=sonar.int.example.internal for SonarQube. On ollama1 use ollama, open-webui, jadx-headless-mcp, ghidra-headless-mcp, nginx, or ssh."""
        return request("status", host, service=service)

    def ssh_read_logs(self, service: str, lines: int = 25, host: str = "ollama1") -> dict:
        """Read up to 100 service journal lines. Graylog: graylog-server. SonarQube: sonarqube."""
        return request("logs", host, service=service, lines=lines)

    def ssh_read_remote_text(self, path: str, host: str = "graylog.int.example.internal") -> dict:
        """Open approved UTF-8 files on Graylog, up to 16 KiB. Package docs, selected /opt docs, and server.log."""
        return request("read_remote_text", host, path=path)

    def ssh_read_application_logs(self, lines: int = 25, host: str = "graylog.int.example.internal") -> dict:
        """Read the last lines of Graylog server.log. Up to 100 lines from its last 32 KiB. Graylog only."""
        return request("application_logs", host, lines=lines)

    def workspace_read_text(self, filename: str, host: str = "ollama1") -> dict:
        """Read a UTF-8 text file from /srv/openwebui-workspace/incoming by filename, up to 16 KiB."""
        return request("read_text", host, filename=filename)

    def scp_upload_from_workspace(self, filename: str, host: str = "ollama1") -> dict:
        """Copy a named file from workspace incoming to the host's isolated staging directory. Maximum 16 MiB."""
        return request("push", host, filename=filename)

    def scp_download_to_workspace(self, filename: str, host: str = "ollama1") -> dict:
        """Copy a named staged file from the host to workspace outgoing. Existing outgoing files are preserved. Maximum 16 MiB."""
        return request("pull", host, filename=filename)
