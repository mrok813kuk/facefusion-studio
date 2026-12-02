# FaceFusion CPU Engine

Separate Render Docker service for FaceFusion 3.9.2.

Required environment variable:
- API_KEY: a long random secret

Persistent storage:
- Mount a Render disk at /var/data.

Endpoints:
- GET /health
- POST /process (multipart source and target, X-API-Key header)
- GET /jobs/{job_id}
- GET /jobs/{job_id}/result

CPU processing is sequential. Large videos may take a long time.
