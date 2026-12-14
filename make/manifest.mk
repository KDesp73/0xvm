# SPDX-License-Identifier: MIT
# 0xvm.toml validation, inspection, and watch helpers.
# Included by the top-level Makefile.

MANIFEST      ?= 0xvm.toml
MANIFEST_TESTS = tests/manifest
BUILD_TOOL    = $(PYTHON) scripts/0xbuild --manifest $(MANIFEST)

.PHONY: manifest-check
manifest-check: ## Validate 0xvm.toml and run the manifest tool tests
	@echo "[RUN] project manifest check"
	@$(BUILD_TOOL) check
	@$(PYTHON) -m unittest discover -s $(MANIFEST_TESTS) -v

.PHONY: manifest-list
manifest-list: ## List tasks and ROM targets from 0xvm.toml
	@$(BUILD_TOOL) list

.PHONY: watch
watch: ## Run a manifest task or ROM target and rerun on changes [WATCH_TARGET=test]
	@$(BUILD_TOOL) watch $(if $(WATCH_TARGET),"$(WATCH_TARGET)",test)
