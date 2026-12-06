"""PyInstaller entry point."""
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from wing_aero_studio.main import main
    main()
