FROM ubuntu:22.04
# Set non-interactive mode for apt
# This prevents some packages from prompting for user input during installation
# install riscv gcc toolchain here instead of in litex_setup to avoid user input during installation
RUN apt-get update  \
    && apt-get install -y \
    wget \
    git \
    build-essential \
    verilator \
    python3.11 \
    python3-pip \
    python3-venv \
    gcc-riscv64-unknown-elf \
    && apt-get clean 

# download working release (2025.12) of litex repository and unpack in seperate folder to avoid issues with litex_setup.py script
# the litex_setup.py of release 2026.04 is not working as it throws an sha error for pythondata-cpu-microwatt Git repository
WORKDIR /downloads
RUN wget https://raw.githubusercontent.com/enjoy-digital/litex/master/litex_setup.py
#RUN wget https://github.com/enjoy-digital/litex/archive/refs/tags/2025.12.tar.gz
#RUN wget https://github.com/enjoy-digital/litex/archive/refs/tags/2026.04.tar.gz
#RUN tar -xvzf 2025.12.tar.gz && rm 2025.12.tar.gz

# setup folder for systembuilder with virtual environment and fentwums generator script
WORKDIR /systembuilder

#Clone OpenEye Repository
RUN git clone https://github.com/Learning-Chips-Lab/OpenEye

RUN python3 -m venv .venv
RUN . .venv/bin/activate && pip install --upgrade pip setuptools
RUN . .venv/bin/activate && pip install wheel meson ninja

COPY ./litex_generator.py .
COPY ./generator_aux_CRG.py .
COPY ./generator_aux_CSR.py .
COPY ./generator_aux_DMA.py .

RUN pip install -r OpenEye/requirements.txt
COPY ./openeye_interface.py OpenEye/src

WORKDIR /litex_install
RUN . /systembuilder/.venv/bin/activate && python3 /downloads/litex_setup.py --init --install --config=full
WORKDIR /litex_install/litex
RUN python3 setup.py install
RUN pip install sphinxcontrib-wavedrom
RUN apt install libcairo2 -y
# RUN apt install libevent-dev libjson-c-dev -y

WORKDIR /systembuilder

# RUN . /systembuilder/.venv/bin/activate && ./litex_setup.py --gcc=riscv

