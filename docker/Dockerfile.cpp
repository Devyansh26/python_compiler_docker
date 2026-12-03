FROM gcc:13.2

# Create non-root user matching the Python sandbox (UID 1000)
RUN useradd -m -u 1000 sandbox

# /build is writable AND exec-allowed so the compiled binary can run.
# /sandbox is the working dir where the runner script lives.
RUN mkdir -p /build /sandbox && \
    chown -R sandbox:sandbox /build /sandbox

WORKDIR /sandbox

# Copy the C++ runner script into the image (self-contained, no bind mounts needed)
COPY cpp_runner.sh /sandbox/cpp_runner.sh
RUN chmod +x /sandbox/cpp_runner.sh && chown sandbox:sandbox /sandbox/cpp_runner.sh

USER sandbox

# The entrypoint decodes code from env vars, compiles, then runs.
CMD ["/sandbox/cpp_runner.sh"]
