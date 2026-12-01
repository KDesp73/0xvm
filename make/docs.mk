# SPDX-License-Identifier: MIT
# Static HTML browser for the markdown files under docs/.
# Included by the top-level Makefile.

$(DOCS_HTML): $(DOCS_SRC) $(DOCS_SCRIPT) | $(BUILD_DIR)
	@echo "[INFO] Building docs browser"
	@python3 $(DOCS_SCRIPT) $@

.PHONY: docs
docs: $(DOCS_HTML) ## Build the HTML docs browser at build/docs/index.html
