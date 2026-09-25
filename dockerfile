# Simple Dockerfile for Python 3.10 environment
FROM python:3.10-slim
WORKDIR /workspace
COPY . /workspace
# No additional dependencies needed
