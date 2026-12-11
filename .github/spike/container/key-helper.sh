#!/bin/sh
# apiKeyHelper for the Builder container: print the current token, log the call.
date -u +%T >> /work/.spike/helper.log
cat /run/hive/token
