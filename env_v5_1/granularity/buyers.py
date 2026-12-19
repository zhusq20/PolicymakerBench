"""Keep supplier resolution at 0.025 weeks and vary only the buyer order multiple."""

from .experiment import main

if __name__ == "__main__":
    main(buyers=True)
