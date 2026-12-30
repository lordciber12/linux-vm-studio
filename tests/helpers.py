"""Shared test doubles for the backend tests."""

from vmstudio import limits
from vmstudio.runner import RecordingRunner, Result

HOST = limits.HostInfo(threads=8, ram_mib=16384, disk_free_gib=500)
URI = "qemu:///session"
V = ["virsh", "-c", URI]


def ok(stdout="", argv=("x",)):
    return Result(tuple(argv), 0, stdout, "")


def fail(stderr="boom", code=1):
    return Result(("x",), code, "", stderr)


def dominfo(state="shut off", cpus=2, mem_kib=2097152):
    return ("Id:             -\nName:           vm\nState:          %s\nCPU(s):         %d\n"
            "Max memory:     %d KiB\nUsed memory:    %d KiB\n" % (state, cpus, mem_kib, mem_kib))


def blklist(*rows):
    body = "".join(" %-6s %-8s %-8s %s\n" % r for r in rows)
    return " Type   Device   Target   Source\n" + "-" * 40 + "\n" + body + "\n"


class ScriptRunner(RecordingRunner):
    """Records calls; answers by exact argv, else by argv[0]/virsh subcommand,
    else success. Also keeps the content of any XML file given to `define`."""

    def __init__(self, responses=None, default=None, by_cmd=None, hook=None):
        super().__init__(responses, default or ok())
        self.by_cmd = by_cmd or {}
        self.hook = hook
        self.defined_xml = []
        self.timeouts = []

    def run(self, argv, timeout=30):
        args = tuple(argv)
        sub = args[3] if args[0] == "virsh" and len(args) > 3 else args[1]
        if sub == "define":
            with open(args[-1], encoding="utf-8") as f:
                self.defined_xml.append(f.read())
            self.define_path = args[-1]
        self.timeouts.append(timeout)
        if self.hook:
            self.hook(args)
        if args not in self.responses and (args[0], sub) in self.by_cmd:
            self.calls.append(args)
            return self.by_cmd[(args[0], sub)]
        return super().run(argv, timeout)
