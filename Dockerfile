FROM ubuntu:24.04

# Pinned versions, so that rebuilding the image gives reproducible results.
# for now using 2026.08 versio of litex
# for the pythondata-cpu-microwatt Git repository.
# Override at build time with e.g. "docker build --build-arg LITEX_TAG=... -t liteximg ."
ARG LITEX_TAG=2026.08
ARG OPENEYE_COMMIT=1df5577353fbb863f5e409a98ff50af0680c7f36

# Non-interactive mode for apt, prevents packages from prompting for user input during installation
ENV DEBIAN_FRONTEND=noninteractive

# Install the riscv gcc toolchain here instead of in litex_setup to avoid user input during installation.
# python3 on Ubuntu 22.04 is Python 3.10, which is used for the virtual environment.
RUN apt-get update \
    && apt-get install -y \
    wget \
    git \
    build-essential \
    verilator \
    python3 \
    python3-pip \
    python3-venv \
    gcc-riscv64-unknown-elf \
    libcairo2 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Setup folder for systembuilder with virtual environment.
# Putting the venv first on PATH activates it for all following RUN steps and for every
# command run in the container, so "pip" and "python3" always refer to the venv.
WORKDIR /systembuilder
RUN python3 -m venv .venv
ENV VIRTUAL_ENV=/systembuilder/.venv
ENV PATH=/systembuilder/.venv/bin:$PATH
RUN pip install --upgrade pip setuptools \
    && pip install wheel meson ninja sphinxcontrib-wavedrom

# Install LiteX (pinned release) into the venv
WORKDIR /litex_install
RUN wget -O /litex_install/litex_setup.py https://raw.githubusercontent.com/enjoy-digital/litex/${LITEX_TAG}/litex_setup.py \
    && python3 litex_setup.py --init --install --config=full --tag=${LITEX_TAG}

# Clone OpenEye repository (pinned commit).
# OpenEye/requirements.txt is not installed: the generator scripts used here only need PyYAML
# (installed with LiteX); the requirements file is for OpenEye's tests and docs (tensorflow, sphinx, cocotb).
WORKDIR /systembuilder
RUN git clone https://github.com/Learning-Chips-Lab/OpenEye \
    && git -C OpenEye checkout ${OPENEYE_COMMIT}

# Copy own scripts last, so that changing them does not invalidate the cached LiteX installation
COPY ./litex_generator.py .
COPY ./generator_aux_CRG.py .
COPY ./generator_aux_CSR.py .
COPY ./generator_aux_DMA.py .
COPY ./openeye_interface.py OpenEye/src
