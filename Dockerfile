FROM python:3.12-slim

WORKDIR /app

# Install only numpy (everything else uses Python 3.12 stdlib)
RUN pip install --no-cache-dir numpy

# Copy application & schema generator files
COPY schema.sql generate_hris_data.py extend_hris_schema.py ai_pms_engine.py server.py ./
COPY static/ ./static/

# Deterministically build the 10-year 5,500-employee HRIS SQLite database at build time
# and remove intermediate CSV exports to keep the container image small & fast
RUN python generate_hris_data.py \
    && python extend_hris_schema.py \
    && rm -rf csv_exports

# Hugging Face Spaces expects apps on port 7860
ENV HOST=0.0.0.0
ENV PORT=7860
EXPOSE 7860

CMD ["python", "server.py"]
