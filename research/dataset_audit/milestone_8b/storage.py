"""Protected, serialized local journal with atomic event publication."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import uuid

from .contracts import validator


class WorkflowError(ValueError):
    """A safe diagnostic which contains no submitted or identifying values."""


def require(condition, message):
    if not condition:
        raise WorkflowError(message)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_account():
    if os.name != "nt":
        return f"uid-{os.getuid()}"
    result = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, check=True)
    sid = re.search(rb"S-1-[0-9-]+", result.stdout)
    require(sid is not None, "Cannot determine the local coordinator account")
    return sid[0].decode("ascii")

def is_reserved_windows_name(name):
    """Reject reserved Windows device names on Python 3.11+."""
    if os.name != "nt":
        return False

    # Python 3.13+ provides the platform's own check.
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(name)

    # Compatibility fallback for older Python versions.
    if name.endswith((" ", ".")) or ":" in name:
        return True

    stem = name.split(".", 1)[0].upper()

    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{i}" for i in range(1, 10))
    reserved.update(f"LPT{i}" for i in range(1, 10))

    return stem in reserved

def private_path(root, relative):
    """Reject symbolic links, junctions and paths escaping the private root."""
    relative = Path(relative)
    require(not relative.is_absolute() and all(
        re.fullmatch(r"[A-Za-z0-9_.-]+", part) and not part.endswith(".")
        and not (os.name == "nt" and is_reserved_windows_name(part))
        for part in relative.parts
    ), "Invalid private artifact path")
    path = root
    for part in relative.parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        require(not stat.S_ISLNK(info.st_mode) and not reparse, "Private artifact path must not redirect")
    return path


def read_bytes(path, *, limit=5 * 1024 * 1024):
    require(path.is_file(), "Required private artifact is missing")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "Private artifact exceeds its size limit")
    return data


def read_json(data):
    def unique_pairs(pairs):
        values = dict(pairs)
        require(len(values) == len(pairs), "Duplicate JSON object fields")
        return values

    try:
        return json.loads(data, object_pairs_hook=unique_pairs)
    except (ValueError, UnicodeError):
        raise WorkflowError("Invalid JSON in a private artifact") from None


def restricted_root(path, *, initialize=False, inspect_tree=False):
    """Fail closed if the coordinator root allows access to other accounts."""
    require(path.is_dir(), "Private workspace has not been initialized")
    if os.name != "nt":
        stat = path.stat()
        require(stat.st_uid == os.getuid() and stat.st_mode & 0o077 == 0, "Private workspace permissions are unsafe")
        return
    script = r"""
    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security') -ErrorAction Stop
    $acl = Get-Acl -LiteralPath $env:ANNOTATION_8B_ACL_PATH
    $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $system = 'S-1-5-18'
    $owner = $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
    if ($env:ANNOTATION_8B_ACL_INIT -eq '1' -and $owner -eq $me -and
        !(Get-ChildItem -LiteralPath $env:ANNOTATION_8B_ACL_PATH -Force | Select-Object -First 1)) {
        $acl.SetAccessRuleProtection($true, $false)
        foreach ($rule in $acl.GetAccessRules($true, $false, [System.Security.Principal.SecurityIdentifier])) {
            $acl.RemoveAccessRuleSpecific($rule)
        }
        foreach ($sid in @($me, $system)) {
            $id = [System.Security.Principal.SecurityIdentifier]::new($sid)
            $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
                $id, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
            $acl.AddAccessRule($rule)
        }
        $directory = [System.IO.DirectoryInfo]::new($env:ANNOTATION_8B_ACL_PATH)
        if ($PSVersionTable.PSEdition -eq 'Desktop') {
            $directory.SetAccessControl($acl)
        } else {
            [System.IO.FileSystemAclExtensions]::SetAccessControl($directory, $acl)
        }
        $acl = Get-Acl -LiteralPath $env:ANNOTATION_8B_ACL_PATH
    }
    $rules = $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
    $allowed = @($rules | Where-Object AccessControlType -eq Allow)
    if (!$acl.AreAccessRulesProtected -or $owner -notin @($me, $system) -or
        @($allowed | Where-Object { $_.IdentityReference.Value -notin @($me, $system) }).Count -gt 0 -or
        $me -notin @($allowed | ForEach-Object { $_.IdentityReference.Value })) { exit 2 }
    if ($env:ANNOTATION_8B_ACL_TREE -eq '1') {
        foreach ($child in (Get-ChildItem -LiteralPath $env:ANNOTATION_8B_ACL_PATH -Force -Recurse)) {
            if ($child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { exit 3 }
            $childAcl = Get-Acl -LiteralPath $child.FullName
            $childOwner = $childAcl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
            $rules = $childAcl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
            if ($childOwner -notin @($me, $system) -or @($rules | Where-Object {
                $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -notin @($me, $system)
            }).Count -gt 0) { exit 3 }
        }
    }
    """
    result = subprocess.run(
        [shutil.which("pwsh.exe") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "ANNOTATION_8B_ACL_PATH": str(path), "ANNOTATION_8B_ACL_INIT": str(int(initialize)),
             "ANNOTATION_8B_ACL_TREE": str(int(inspect_tree))},
        capture_output=True,
    )
    require(result.returncode == 0, "Cannot verify coordinator-only Windows ACL")


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


class Journal:
    def __init__(self, root):
        self.root = root
        self.events = []

    @contextmanager
    def transaction(self):
        restricted_root(self.root, inspect_tree=True)
        mutex = private_path(self.root, ".workflow-mutex")
        fd = os.open(mutex, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+b", buffering=0) as stream:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.events = self.read()
            yield self
        # Closing the descriptor releases the OS lock, including on process exit.

    def read(self):
        folder = private_path(self.root, "audit")
        result = []
        for seq, entry in enumerate(sorted(folder.iterdir()), 1):
            name = f"{seq:08d}"
            require(entry == private_path(folder, name), "Audit sequence is incomplete or invalid")
            event = read_json(read_bytes(private_path(entry, "event.json")))
            require(isinstance(event, dict), "Invalid audit event")
            header = {k: v for k, v in event.items() if k != "event_id"}
            previous = result[-1]["event_id"] if result else None
            require(event.get("event_id") == sha(json_bytes(header))
                    and event.get("previous_event_id") == previous and event.get("sequence") == seq
                    and validator.utc(event.get("timestamp_utc")) is not None, "Audit chain integrity failure")
            files = event.get("files")
            require(isinstance(files, dict) and sorted(p.name for p in entry.iterdir()) == sorted([*files, "event.json"]),
                    "Audit artifact inventory mismatch")
            for filename, checksum in files.items():
                require(sha(read_bytes(private_path(entry, filename), limit=25 * 1024 * 1024)) == checksum,
                        "Audit artifact checksum mismatch")
            result.append(event)
        return result

    def latest(self, event_type, **matches):
        return next((e for e in reversed(self.events) if e["event_type"] == event_type
                     and all(e["details"].get(k) == v for k, v in matches.items())), None)

    def artifact(self, event, name):
        entry = private_path(self.root, f"audit/{event['sequence']:08d}")
        data = read_bytes(private_path(entry, name), limit=25 * 1024 * 1024)
        require(sha(data) == event["files"].get(name), "Audit artifact changed during operation")
        return data

    def append(self, event_type, now, actor, details, files=None, outcome="OK"):
        files = files or {}
        sequence = len(self.events) + 1
        previous = self.events[-1]["event_id"] if self.events else None
        event = {
            "schema_version": 1, "sequence": sequence, "previous_event_id": previous,
            "event_type": event_type, "timestamp_utc": now, "actor_role": "COORDINATOR",
            "actor_id": actor, "outcome": outcome, "details": details,
            "files": {name: sha(data) for name, data in files.items()},
        }
        event["event_id"] = sha(json_bytes(event))
        folder = private_path(self.root, "audit")
        target = private_path(folder, f"{sequence:08d}")
        require(not target.exists(), "Concurrent audit publication")
        # Work-in-progress is separate from the journal. An interrupted staging
        # write can never become a receipt or advance the workflow.
        stage = private_path(self.root, f"staging/event-{uuid.uuid4().hex}")
        # Inherit the private parent's DACL. Windows tempfile's 0700 mode
        # creates a different, explicit ACL which can retain broader grants.
        stage.mkdir()
        try:
            for name, data in files.items():
                write_new(private_path(stage, name), data)
            write_new(stage / "event.json", json_bytes(event))
            stage.rename(target)
        finally:
            if stage.exists():
                for name in (*files, "event.json"):
                    private_path(stage, name).unlink(missing_ok=True)
                stage.rmdir()
        self.events.append(event)
        return event
