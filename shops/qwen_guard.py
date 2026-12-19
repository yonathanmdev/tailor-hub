"""Linux shared-hosting limits. No daemon or waiting queue."""
from contextlib import contextmanager
import os
import time


@contextmanager
def inference_slot(folder):
    """One admission per minute across all Passenger workers, even on failures."""
    import fcntl

    with (folder / "last-start").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        now = time.time()
        stat = os.fstat(lock.fileno())
        if stat.st_size and now - stat.st_mtime < 60:
            raise BlockingIOError("Local model cooling down")
        lock.truncate(0)
        lock.write(b"1")
        lock.flush()
        yield lock.fileno()


def run(command):
    """Set limits in a dedicated child, never in the serving Python process."""
    import resource

    os.nice(15)
    # Pin the runner to one allowed CPU, including any helper threads.
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    for name, cap in ((resource.RLIMIT_CPU, 12), (resource.RLIMIT_AS, 1200 * 1024**2),
                      (resource.RLIMIT_CORE, 0)):
        soft, hard = resource.getrlimit(name)
        cap = min([cap] + [v for v in (soft, hard) if v != resource.RLIM_INFINITY])
        resource.setrlimit(name, (cap, cap))
    os.execv(command[0], command)


if __name__ == "__main__":
    import sys
    run(sys.argv[1:])
