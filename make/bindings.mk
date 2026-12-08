# SPDX-License-Identifier: MIT
# Python, Rust, and JavaScript embedding binding checks.
# Included by the top-level Makefile.

# Embedding applications should not load a sanitizer-instrumented shared
# library into Python or a third-party process. Build a separate, optimized copy
# of the core under build/bindings/ so `make bindings-check` works after either
# a debug or a release `make libs`.
BINDING_BUILD_DIR  = $(BUILD_DIR)/bindings
BINDING_OBJ        = $(patsubst $(SRC_DIR)/%.c,$(BINDING_BUILD_DIR)/%.o,$(SRC))
BINDING_DEP        = $(BINDING_OBJ:.o=.d)
BINDING_LIB_STATIC = $(BINDING_BUILD_DIR)/lib0xvm.a
BINDING_LIB_SHARED = $(BINDING_BUILD_DIR)/lib0xvm.so
BINDING_LIBS       = $(BINDING_LIB_STATIC) $(BINDING_LIB_SHARED)
BINDING_CFLAGS     = $(filter-out -fsanitize=%,$(CFLAGS)) -O2
BINDING_LDFLAGS    = $(filter-out -fsanitize=%,$(LDFLAGS))

.PHONY: bindings
bindings: $(BINDING_LIBS) ## Build an unsanitized lib0xvm for embedding and the language bindings

.PHONY: bindings-check
bindings-check: python-binding-check rust-binding-check js-binding-check ## Run every binding check available on this machine
	@echo "[RUN] binding checks complete"

$(BINDING_BUILD_DIR):
	@mkdir -p $@

$(BINDING_BUILD_DIR)/%.o: $(SRC_DIR)/%.c | $(BINDING_BUILD_DIR)
	@echo "[INFO] Compiling $< for bindings"
	$(CC) $(BINDING_CFLAGS) -c -o $@ $<

$(BINDING_LIB_STATIC): $(BINDING_OBJ)
	@echo "[INFO] Building lib0xvm for bindings (static)"
	ar rcs $@ $(BINDING_OBJ)

$(BINDING_LIB_SHARED): $(BINDING_OBJ)
	@echo "[INFO] Building lib0xvm for bindings (shared)"
	$(CC) $(SHARED_FLAG) -o $@ $(BINDING_OBJ) $(BINDING_LDFLAGS)

.PHONY: python-binding-check
ifeq ($(PYTHON_FOUND),yes)
python-binding-check: $(BINDING_LIB_SHARED) ## Run the Python binding tests
	@echo "[RUN] Python binding check"
	@LIB0XVM_PATH=$(abspath $(BINDING_LIB_SHARED)) \
		PYTHONPATH=$(BINDINGS_DIR)/python \
		$(PYTHON) -m unittest discover -s $(BINDINGS_DIR)/python/tests -v
else
python-binding-check:
	@echo "[WARN] $(PYTHON) not found; skipping Python binding check"
endif

.PHONY: rust-binding-check
ifeq ($(CARGO_FOUND),yes)
rust-binding-check: ## Run the Rust binding tests
	@echo "[RUN] Rust binding check"
	@$(CARGO) test --manifest-path $(BINDINGS_DIR)/rust/Cargo.toml
else
rust-binding-check:
	@echo "[WARN] cargo not found; skipping Rust binding check"
endif

.PHONY: js-binding-check
ifeq ($(EMCC_FOUND),yes)
ifeq ($(NODE_FOUND),yes)
js-binding-check: $(WASM_JS) ## Run the JavaScript binding tests
	@echo "[RUN] JavaScript binding check"
	@$(NODE) --test $(BINDINGS_DIR)/js/test.mjs
else
js-binding-check: $(WASM_JS)
	@echo "[WARN] node not found; skipping JavaScript binding check"
endif
else
js-binding-check:
	@echo "[WARN] emcc not found; skipping JavaScript binding check"
endif

-include $(BINDING_DEP)
