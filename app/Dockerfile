# Standard library only, so there is nothing to install.
FROM python:3.12-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY flowwatch ./flowwatch
USER 10001:10001
ENTRYPOINT ["python", "-m", "flowwatch"]
CMD ["/etc/flow-watch/watch.json", "/etc/flow-baseline/baseline.json"]
