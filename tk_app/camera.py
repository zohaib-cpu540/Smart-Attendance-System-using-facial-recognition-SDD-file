"""Webcam reader. Runs in its own thread so the window never freezes."""
import sys
import threading
import time

import cv2


class Camera:
    # Same size a browser gives for getUserMedia({video: true}), so face_utils
    # receives the frames it was tuned for.
    WIDTH, HEIGHT = 640, 480

    def __init__(self, index=0):
        self.index = index
        self.error = None
        self._frame = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def latest(self):
        """Newest frame as an RGB array, or None if there is none yet."""
        with self._lock:
            return self._frame

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _open(self):
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
        for backend in backends:
            cap = cv2.VideoCapture(self.index, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.WIDTH)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.HEIGHT)
                return cap
            cap.release()
        return None

    def _run(self):
        cap = self._open()
        if cap is None:
            self.error = (f"Camera {self.index} could not be opened. Check that it is connected "
                          "and not in use by another app.")
            return
        failures = 0
        try:
            while not self._stop.is_set():
                ok, bgr = cap.read()
                if not ok:
                    failures += 1
                    if failures > 50:
                        self.error = "The camera stopped sending video."
                        return
                    time.sleep(0.05)
                    continue
                failures = 0
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                with self._lock:
                    self._frame = rgb
        finally:
            cap.release()
            with self._lock:
                self._frame = None
