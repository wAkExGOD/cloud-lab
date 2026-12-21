FROM python:3.12-slim
RUN pip install --no-cache-dir boto3==1.40.76
WORKDIR /app
COPY *.py ./
ENTRYPOINT ["python", "-u"]
