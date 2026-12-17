"""Create an isolated depot with random demo access keys."""

from .depot import provision

if __name__ == "__main__":
    for name, key in provision().items():
        print(f"{name:14} {key}")
