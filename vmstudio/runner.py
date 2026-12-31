"""Command runner: argv lists only, never a shell."""

import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Result:
    argv: Tuple[str, ...]
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _check_argv(argv: Sequence[str]) -> Tuple[str, ...]:
    if isinstance(argv, (str, bytes)) or not argv:
        raise TypeError("argv must be a non-empty list of strings")
    if not all(isinstance(a, str) for a in argv):
        raise TypeError("argv must contain only strings")
    return tuple(argv)


class Runner:
    """Runs real commands with shell=False."""

    def run(self, argv: Sequence[str], timeout: Optional[float] = 30) -> Result:
        args = _check_argv(argv)
        try:
            p = subprocess.run(
                list(args), shell=False, capture_output=True, text=True,
                timeout=timeout, check=False,
            )
        except FileNotFoundError as e:
            return Result(args, 127, "", str(e))
        except subprocess.TimeoutExpired:
            return Result(args, 124, "", "timeout")
        return Result(args, p.returncode, p.stdout, p.stderr)


class RecordingRunner:
    """Test double: records calls, returns canned results keyed by argv."""

    def __init__(self, responses: Optional[Dict[Tuple[str, ...], Result]] = None,
                 default: Optional[Result] = None):
        self.responses = {tuple(k): v for k, v in (responses or {}).items()}
        self.default = default
        self.calls: List[Tuple[str, ...]] = []

    def run(self, argv: Sequence[str], timeout: Optional[float] = 30) -> Result:
        args = _check_argv(argv)
        self.calls.append(args)
        if args in self.responses:
            return self.responses[args]
        if self.default is not None:
            return self.default
        return Result(args, 127, "", "no canned result")
