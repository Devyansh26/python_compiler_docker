FROM eclipse-temurin:17-jdk

# Run as UID 1000 to match the Python/C++ sandboxes. The temurin base image
# already ships a user at UID 1000, so only create one if that UID is free.
RUN id -u 1000 >/dev/null 2>&1 || useradd -m -u 1000 sandbox

# /build is a writable tmpfs at runtime and holds the .java source + .class
# output. /sandbox is the working dir where the runner script lives.
RUN mkdir -p /build /sandbox && \
    chown -R 1000:0 /build /sandbox && \
    chmod -R 0775 /build /sandbox

WORKDIR /sandbox

# Copy the Java runner script into the image (self-contained, no bind mounts)
COPY java_runner.sh /sandbox/java_runner.sh
RUN chmod 0755 /sandbox/java_runner.sh && chown 1000:0 /sandbox/java_runner.sh

USER 1000

# The entrypoint decodes code from env vars, compiles with javac, then runs.
CMD ["/sandbox/java_runner.sh"]
