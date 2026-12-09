FROM ubuntu:24.04

# Pinned versions, so that rebuilding the image gives reproducible results.
# - LITEX_TAG:      release used for all LiteX repositories (cores, CPUs, ...), except the two below.
# - LITEX_COMMIT:   LiteX master commit (7 Dec 2026). Also provides litex_setup.py and litex_repos.py.
# - LITEETH_COMMIT: LiteEth master commit (1 Dec 2026). Needed for the 10BASE-T and GateMate
#                   1000BASE-X PHYs, which are not in a release yet (at least commit 69606c1, 23 Oct 2026).
# Override at build time with e.g. "docker build --build-arg LITEETH_COMMIT=... -t liteximg ."
ARG LITEX_TAG=2026.08
ARG LITEX_COMMIT=210fd960858244439d7cb0d3a5073fa0803930a5
ARG LITEETH_COMMIT=9c0fae3f19bc4d9dbf261fb52d98a32c8236a2e6
ARG OPENEYE_COMMIT=1df5577353fbb863f5e409a98ff50af0680c7f36

# Non-interactive mode for apt, prevents packages from prompting for user input during installation
ENV DEBIAN_FRONTEND=noninteractive

# Install the riscv gcc toolchain here instead of in litex_setup to avoid user input during installation.
# python3 on Ubuntu 24.04 is Python 3.12, which is used for the virtual environment.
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

# Install LiteX into the venv:
# 1. litex_setup.py and its repository list litex_repos.py are taken from LITEX_COMMIT. --dev stops
#    litex_setup.py from replacing both with the current master versions on every build.
#    GITHUB_ACTIONS=true keeps the https URLs (otherwise --dev switches to git@github.com URLs,
#    which need an SSH key).
# 2. --init clones all repositories at the LITEX_TAG release (repositories without release tags,
#    e.g. migen and the CPU data packages, use the commits/branches given in litex_repos.py).
# 3. litex and liteeth are moved to their master commits before --install, so the editable
#    installation uses the pinned commits.
WORKDIR /litex_install
RUN wget -O litex_setup.py https://raw.githubusercontent.com/enjoy-digital/litex/${LITEX_COMMIT}/litex_setup.py \
    && wget -O litex_repos.py https://raw.githubusercontent.com/enjoy-digital/litex/${LITEX_COMMIT}/litex_repos.py \
    && GITHUB_ACTIONS=true python3 litex_setup.py --dev --init --config=full --tag=${LITEX_TAG} \
    && git -C litex checkout --quiet ${LITEX_COMMIT} \
    && git -C liteeth checkout --quiet ${LITEETH_COMMIT} \
    && GITHUB_ACTIONS=true python3 litex_setup.py --dev --install --config=full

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
