FROM public.ecr.aws/aws-cli/aws-cli:latest

RUN yum -y install python3 python3-pip && \
    pip3 install --no-cache-dir fastapi uvicorn && \
    yum clean all

WORKDIR /app
COPY app.py /app/app.py

ENTRYPOINT []
CMD ["python3", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
