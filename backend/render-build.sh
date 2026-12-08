#!/usr/bin/env bash
# Exit on error
set -o errexit

# Upgrade pip to ensure we get the latest wheels
pip install --upgrade pip

# Install dependencies
# Using --prefer-binary to avoid compiling from source when wheels are available but slightly older
# requirements.txt also installs the spaCy model from a pinned wheel URL.
pip install -r requirements.txt --prefer-binary
