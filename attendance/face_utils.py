import face_recognition
import numpy as np
import base64
import cv2
import io
import time
import threading
from PIL import Image

# ============================================================
# PERFORMANCE-OPTIMIZED FACE RECOGNITION UTILITIES
# ============================================================
# Key optimizations:
# 1. Frame downscaling (process at 1/4 resolution for detection)
# 2. Pre-compute face locations before encoding (avoids double detection)
# 3. In-memory encoding cache (avoids DB + JSON parsing per frame)
# 4. Batch numpy operations for distance computation
# 5. Configurable detection model (hog = fast, cnn = accurate)
# ============================================================

# --- Configuration ---
FACE_DETECTION_MODEL = "hog"         # "hog" (fast, CPU) or "cnn" (accurate, GPU)
FRAME_SCALE_FACTOR = 0.25            # Downscale to 25% for face detection (4x speedup)
ENCODING_SCALE_FACTOR = 0.5          # Downscale to 50% for encoding extraction (balance)
FACE_MATCH_TOLERANCE = 0.45          # Lower = stricter matching
NUM_JITTERS = 1                       # Re-samples for encoding (1 = fast, higher = accurate)


# --- In-Memory Encoding Cache ---
class EncodingCache:
    """
    Thread-safe cache that stores pre-computed numpy arrays of student encodings.
    Avoids repeated DB queries and JSON deserialization on every frame.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._encodings = []       # List of numpy arrays
        self._students = []        # Corresponding student objects
        self._student_ids = set()  # Track which students are cached
        self._last_refresh = 0
        self._cache_ttl = 30       # Refresh cache every 30 seconds

    def needs_refresh(self):
        return (time.time() - self._last_refresh) > self._cache_ttl

    def refresh(self, students_queryset):
        """Rebuild cache from queryset. Call when students change or cache expires."""
        with self._lock:
            encodings = []
            student_list = []
            for student in students_queryset:
                try:
                    enc = student.get_encoding()
                    if enc:
                        encodings.append(np.array(enc, dtype=np.float64))
                        student_list.append(student)
                except (ValueError, TypeError):
                    continue

            self._encodings = encodings
            self._students = student_list
            self._student_ids = {s.pk for s in student_list}
            self._last_refresh = time.time()

    def invalidate(self):
        """Force cache refresh on next access."""
        with self._lock:
            self._last_refresh = 0

    def get_data(self):
        """Returns (encodings_list, students_list) tuple."""
        with self._lock:
            return self._encodings.copy(), self._students.copy()

    @property
    def is_empty(self):
        return len(self._encodings) == 0


# Global cache instance
_encoding_cache = EncodingCache()


def get_encoding_cache():
    """Get the global encoding cache instance."""
    return _encoding_cache


def invalidate_cache():
    """Call this when a student is added/edited/deleted."""
    _encoding_cache.invalidate()


# --- Core Functions ---

def encode_face(image_path):
    """
    Extracts 128-dimensional face encoding from an image file.
    Uses full resolution for registration (accuracy matters more than speed here).
    Returns the encoding list or None if no face is detected.
    """
    image = face_recognition.load_image_file(image_path)

    # For registration, use full image but limit to reasonable size
    height, width = image.shape[:2]
    max_dim = 1024
    if max(height, width) > max_dim:
        scale = max_dim / max(height, width)
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    # Detect face locations first, then encode only those regions
    face_locations = face_recognition.face_locations(image, model=FACE_DETECTION_MODEL)
    if not face_locations:
        return None

    encodings = face_recognition.face_encodings(image, known_face_locations=face_locations, num_jitters=2)
    if encodings:
        return encodings[0].tolist()
    return None


def decode_base64_image(base64_string):
    """
    Decodes a base64 string into a RGB numpy array (optimized path).
    """
    if "base64," in base64_string:
        base64_string = base64_string.split("base64,")[1]

    img_data = base64.b64decode(base64_string)
    # Use cv2 directly for faster decoding (avoids PIL overhead)
    nparr = np.frombuffer(img_data, np.uint8)
    img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        return None
    return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)


def get_face_encodings_fast(image_rgb):
    """
    Optimized face encoding extraction:
    1. Downscale image for face detection (fast)
    2. Scale face locations back to encoding resolution
    3. Extract encodings at higher (but not full) resolution
    
    Returns list of encoding arrays (numpy).
    """
    if image_rgb is None:
        return []

    height, width = image_rgb.shape[:2]

    # Step 1: Downscale for face DETECTION (very fast)
    small_frame = cv2.resize(image_rgb, None,
                             fx=FRAME_SCALE_FACTOR,
                             fy=FRAME_SCALE_FACTOR,
                             interpolation=cv2.INTER_LINEAR)

    # Detect faces on small frame
    face_locations_small = face_recognition.face_locations(small_frame, model=FACE_DETECTION_MODEL)

    if not face_locations_small:
        return []

    # Step 2: Scale locations to encoding resolution
    # We'll extract encodings at ENCODING_SCALE_FACTOR resolution for balance
    encoding_frame = cv2.resize(image_rgb, None,
                                fx=ENCODING_SCALE_FACTOR,
                                fy=ENCODING_SCALE_FACTOR,
                                interpolation=cv2.INTER_LINEAR)

    scale_ratio = ENCODING_SCALE_FACTOR / FRAME_SCALE_FACTOR
    face_locations_scaled = []
    for (top, right, bottom, left) in face_locations_small:
        face_locations_scaled.append((
            int(top * scale_ratio),
            int(right * scale_ratio),
            int(bottom * scale_ratio),
            int(left * scale_ratio)
        ))

    # Step 3: Extract encodings at encoding resolution with known locations
    encodings = face_recognition.face_encodings(
        encoding_frame,
        known_face_locations=face_locations_scaled,
        num_jitters=NUM_JITTERS
    )

    return encodings


def get_encoding_from_base64(base64_string):
    """
    Extracts encoding from a base64 image string (returns first face).
    Optimized version using fast pipeline.
    """
    image_rgb = decode_base64_image(base64_string)
    if image_rgb is None:
        return None

    encodings = get_face_encodings_fast(image_rgb)
    if encodings:
        return encodings[0].tolist()
    return None


def get_all_encodings_from_base64(base64_string):
    """
    Extracts encodings from a base64 image string for ALL faces detected.
    Returns list of numpy arrays (not lists) for direct comparison.
    """
    image_rgb = decode_base64_image(base64_string)
    if image_rgb is None:
        return []

    return get_face_encodings_fast(image_rgb)


def compare_faces_batch(captured_encodings, known_encodings, known_students, tolerance=FACE_MATCH_TOLERANCE):
    """
    Optimized batch comparison: compares multiple captured encodings against
    all known students in a single vectorized operation.
    
    Args:
        captured_encodings: list of numpy arrays (from current frame)
        known_encodings: list of numpy arrays (from cache)
        known_students: list of Student objects (parallel to known_encodings)
        tolerance: max distance threshold
        
    Returns:
        List of (student, confidence) tuples for each captured encoding.
        Returns (None, 0.0) for unrecognized faces.
    """
    if not captured_encodings or not known_encodings:
        return [(None, 0.0)] * len(captured_encodings) if captured_encodings else []

    # Build known encodings matrix once (N x 128)
    known_matrix = np.array(known_encodings)
    results = []

    for captured_enc in captured_encodings:
        captured_np = np.array(captured_enc, dtype=np.float64)

        # Vectorized distance computation (much faster than loop)
        distances = np.linalg.norm(known_matrix - captured_np, axis=1)

        min_idx = int(np.argmin(distances))
        min_distance = distances[min_idx]
        confidence = max(0.0, 1.0 - min_distance)

        if min_distance <= tolerance:
            results.append((known_students[min_idx], float(confidence)))
        else:
            results.append((None, float(confidence)))

    return results


def compare_faces(captured_encoding, known_students, tolerance=FACE_MATCH_TOLERANCE):
    """
    Legacy single-face comparison (kept for backward compatibility).
    Compares a captured face encoding against a list of known student objects.
    Returns (student_object, confidence_score) or (None, 0.0).
    """
    if not captured_encoding or not known_students:
        return None, 0.0

    known_encodings = []
    valid_students = []
    for s in known_students:
        try:
            enc = s.get_encoding()
            if enc:
                known_encodings.append(np.array(enc, dtype=np.float64))
                valid_students.append(s)
        except (ValueError, TypeError):
            continue

    if not known_encodings:
        return None, 0.0

    captured_np = np.array(captured_encoding, dtype=np.float64)
    known_matrix = np.array(known_encodings)

    # Vectorized distance computation
    distances = np.linalg.norm(known_matrix - captured_np, axis=1)

    min_idx = int(np.argmin(distances))
    min_distance = distances[min_idx]
    confidence = max(0.0, 1.0 - min_distance)

    if min_distance <= tolerance:
        return valid_students[min_idx], float(confidence)

    return None, float(confidence)
