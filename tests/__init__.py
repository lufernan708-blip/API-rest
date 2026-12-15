import base64
import os

os.environ["JWT_SECRET"] = "test-jwt-secret-that-is-never-used-in-production"
os.environ["ENCRYPTION_KEY"] = base64.b64encode(b"t" * 32).decode("ascii")
