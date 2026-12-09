import hashlib
import os
import time
import zipfile
from typing import Any, Dict, List, Optional

BASE = "/srv/reverse-engineering/samples/graylog"


class Tools:
    def list_dir(self, path: str = BASE, recursive: bool = False) -> Dict[str, Any]:
        """List files under a directory with size, mtime and sha256. Read-only.

        Args:
            path: Directory to list. Defaults to the graylog samples dir.
            recursive: Descend into subdirectories.
        """
        files: List[Dict[str, Any]] = []
        if not os.path.isdir(path):
            return {"error": f"not a directory: {path}", "exists": os.path.exists(path)}
        for root, dirs, names in os.walk(path if recursive else path):
            if not recursive:
                dirs[:] = []
            for n in sorted(names):
                p = os.path.join(root, n)
                try:
                    st = os.stat(p)
                except OSError as e:
                    files.append({"path": p, "error": str(e)})
                    continue
                entry: Dict[str, Any] = {
                    "path": p,
                    "size": st.st_size,
                    "mtime": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(st.st_mtime)),
                }
                h = hashlib.sha256()
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                entry["sha256"] = h.hexdigest()
                files.append(entry)
        return {"root": path, "count": len(files), "files": files}

    def jar_inventory(self, path: str = '/app/backend/data/jar-samples/graylog-plugin-enterprise-7.2.2.jar', max_entry_names: int = 300) -> Dict[str, Any]:
        """Summarise a jar/zip: total entries, top packages, notable files.

        Args:
            path: Container path to the JAR. Defaults to the local Graylog Enterprise 7.2.2 copy.
            max_entry_names: Cap on sample class names returned.
        """
        if path == '/srv/reverse-engineering/samples/graylog-plugin-enterprise-7.2.2.jar':
            path = '/app/backend/data/jar-samples/graylog-plugin-enterprise-7.2.2.jar'
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            packages: Dict[str, int] = {}
            for n in names:
                if n.endswith(".class"):
                    pkg = "/".join(n.split("/")[:-2])
                    packages[pkg] = packages.get(pkg, 0) + 1
            top = sorted((v, k) for k, v in packages.items())
            top_pkg = [k for v, k in top[-40:]][::-1]
            notable = [n for n in names if not n.endswith(".class")][:200]
            license_classes = [n for n in names if "license" in n.lower()][:200]
            sample = [n for n in names if n.endswith(".class")][:max_entry_names]
            manifest = ""
            try:
                with z.open("META-INF/MANIFEST.MF") as m:
                    manifest = m.read(8192).decode("utf-8", "replace")
            except KeyError:
                pass
            return {
                "path": path,
                "total_entries": len(names),
                "class_count": sum(1 for n in names if n.endswith(".class")),
                "top_packages": top_pkg,
                "notable_files": notable,
                "license_related": license_classes,
                "manifest": manifest,
                "sample_classes": sample,
            }

    def read_entry(self, path: str, entry: str, max_bytes: int = 65536) -> str:
        """Read a text entry inside a jar (MANIFEST.MF, plugin descriptors, etc.).

        Args:
            path: Jar path.
            entry: Entry name inside the jar.
            max_bytes: Cap on bytes returned.
        """
        with zipfile.ZipFile(path) as z:
            with z.open(entry) as e:
                return e.read(max_bytes).decode("utf-8", "replace")
