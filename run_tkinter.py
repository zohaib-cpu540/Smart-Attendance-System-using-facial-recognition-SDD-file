"""Start the Tkinter desktop app:  python run_tkinter.py"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from tk_app.app import main

if __name__ == "__main__":
    main()
