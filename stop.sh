#!/bin/bash
# Stops Trackerr and keeps your data.
cd "$(dirname "$0")" && docker compose down
