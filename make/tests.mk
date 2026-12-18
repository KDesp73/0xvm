# SPDX-License-Identifier: MIT
# Test fixtures, scripted debugger checks, and the aggregate test target.
# Included by the top-level Makefile.

$(CONFORMANCE_ROM): $(TEST_DIR)/conformance.asm $(STDLIB_SRC) $(BUILD_DIR)/0xasm | $(BUILD_DIR)
	@echo "[INFO] Building conformance ROM"
	@./$(BUILD_DIR)/0xasm $< -o $@

.PHONY: conformance
conformance: $(CONFORMANCE_ROM) ## Build the executable v2 conformance ROM

.PHONY: conformance-check
conformance-check: conformance $(BUILD_DIR)/0xvm ## Run the conformance ROM through the CLI host
	@echo "[RUN] CLI conformance check"
	@printf 'B-7\nhey\n' | ./$(BUILD_DIR)/0xvm $(CONFORMANCE_ROM) 2>/dev/null \
		| sed '/^\[INFO\] /d; s/\r$$//' > $(BUILD_DIR)/conformance-actual.txt
	@diff -u $(CONFORMANCE_EXPECTED) $(BUILD_DIR)/conformance-actual.txt

.PHONY: debugger-check
debugger-check: $(BUILD_DIR)/0xdb examples/gcd.asm $(DEBUGGER_SCRIPT) $(DEBUGGER_EXPECTED) ## Run a scripted 0xdb session
	@echo "[RUN] 0xdb command check"
	@./$(BUILD_DIR)/0xdb examples/gcd.asm -x $(DEBUGGER_SCRIPT) \
		> $(BUILD_DIR)/debugger-actual.raw.txt && \
		sed 's/\r$$//' $(BUILD_DIR)/debugger-actual.raw.txt \
		> $(BUILD_DIR)/debugger-actual.txt
	@diff -u $(DEBUGGER_EXPECTED) $(BUILD_DIR)/debugger-actual.txt

.PHONY: lua-debug-check
lua-debug-check: $(BUILD_DIR)/0xdb $(BUILD_DIR)/lua-control.rom \
                 $(BUILD_DIR)/lua-control.asm $(BUILD_DIR)/lua-control.lumap \
                 $(LUA_DEBUG_SCRIPT) $(LUA_DEBUG_EXPECTED) ## Step Lua source via 0xdb
	@echo "[RUN] 0xdb Lua source-map check"
	@./$(BUILD_DIR)/0xdb $(BUILD_DIR)/lua-control.rom \
		-s $(BUILD_DIR)/lua-control.asm -m $(BUILD_DIR)/lua-control.lumap \
		-x $(LUA_DEBUG_SCRIPT) > $(BUILD_DIR)/lua-debug-actual.raw.txt && \
		sed 's/\r$$//' $(BUILD_DIR)/lua-debug-actual.raw.txt \
		> $(BUILD_DIR)/lua-debug-actual.txt
	@diff -u $(LUA_DEBUG_EXPECTED) $(BUILD_DIR)/lua-debug-actual.txt

EXPORT_CHECK_DIR = $(BUILD_DIR)/export-check
ifeq ($(EMCC_FOUND),yes)
EXPORT_CHECK_DEPS = $(WASM_JS)
else
EXPORT_CHECK_DEPS =
endif

$(EXPORT_CHECK_DIR): | $(BUILD_DIR)
	@mkdir -p $@

.PHONY: export-check
export-check: $(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) $(LIB_STATIC) \
              $(EXPORT_CHECK_DEPS) | $(EXPORT_CHECK_DIR) ## Check 0xexport targets and extension inference
	@echo "[RUN] 0xexport checks"
	@./$(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) -o $(EXPORT_CHECK_DIR)/rom.h
	@grep -q '^#define ROM_LEN ' $(EXPORT_CHECK_DIR)/rom.h
	@printf '#include "rom.h"\nint main(void) { return ROM_LEN == 0; }\n' \
		> $(EXPORT_CHECK_DIR)/header-test.c
	@$(CC) -Wall -Wextra -I$(EXPORT_CHECK_DIR) -I$(INCLUDE_DIR) \
		-fsyntax-only $(EXPORT_CHECK_DIR)/header-test.c
	@./$(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) -o $(EXPORT_CHECK_DIR)/rom.c
	@grep -q 'static const unsigned char ROM\[ROM_LEN\]' $(EXPORT_CHECK_DIR)/rom.c
	@$(CC) -Wall -Wextra -I$(INCLUDE_DIR) -I$(BUILD_DIR) \
		$(EXPORT_CHECK_DIR)/rom.c $(LIB_STATIC) -o $(EXPORT_CHECK_DIR)/launcher $(LDFLAGS)
	@printf 'B-7\nhey\n' | $(EXPORT_CHECK_DIR)/launcher 2>/dev/null \
		| sed 's/\r$$//' > $(EXPORT_CHECK_DIR)/launcher-actual.txt
	@diff -u $(CONFORMANCE_EXPECTED) $(EXPORT_CHECK_DIR)/launcher-actual.txt
	@./$(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) -o $(EXPORT_CHECK_DIR)/explicit.html \
		--target header
	@grep -q '^#ifndef EXPLICIT_H' $(EXPORT_CHECK_DIR)/explicit.html
	@if ./$(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) \
		-o $(EXPORT_CHECK_DIR)/rom.bin >/dev/null 2>&1; then \
		echo "[ERRO] 0xexport accepted an unknown output extension" >&2; exit 1; \
	fi
	@if [ "$(EMCC_FOUND)" = yes ]; then \
		./$(BUILD_DIR)/0xexport $(CONFORMANCE_ROM) -o $(EXPORT_CHECK_DIR)/rom.html && \
		grep -q 'RUNTIME_JS_B64' $(EXPORT_CHECK_DIR)/rom.html && \
		grep -q 'WASM_B64' $(EXPORT_CHECK_DIR)/rom.html && \
		grep -q 'ROM_B64' $(EXPORT_CHECK_DIR)/rom.html && \
		! grep -q '<script[^>]*src=' $(EXPORT_CHECK_DIR)/rom.html && \
		! grep -q '<link[^>]*href=' $(EXPORT_CHECK_DIR)/rom.html && \
		if [ "$(NODE_FOUND)" = yes ]; then \
			$(NODE) $(TEST_DIR)/export-html-smoke.mjs $(EXPORT_CHECK_DIR)/rom.html; \
		else \
			echo "[INFO] node not found; skipping HTML export smoke test"; \
		fi; \
	else \
		echo "[INFO] emcc not found; skipping HTML export check"; \
	fi

.PHONY: test
test: $(TEST_BIN) $(BUILD_DIR)/0xvm ## Build and run the test app and conformance checks
	@echo "[RUN] 0xtest"
	@$(TEST_BIN)
	@$(MAKE) --no-print-directory conformance-check
	@$(MAKE) --no-print-directory lua-check
	@$(MAKE) --no-print-directory lua-device-check
	@$(MAKE) --no-print-directory lua-raycaster-check
	@$(MAKE) --no-print-directory debugger-check
	@$(MAKE) --no-print-directory lua-debug-check
	@$(MAKE) --no-print-directory export-check
	@$(MAKE) --no-print-directory boot-check
	@$(MAKE) --no-print-directory snake-check
	@$(MAKE) --no-print-directory typography-check
	@$(MAKE) --no-print-directory sdl-check
ifeq ($(EMCC_FOUND),yes)
	@$(MAKE) --no-print-directory wasm-check
endif

FUZZ_CC       ?= clang
FUZZ_CORPUS    = $(BUILD_DIR)/fuzz-corpus
FUZZ_SECONDS  ?= 30
FUZZ_SEEDS    ?= examples/counter.asm examples/gcd.asm examples/features.asm
FUZZ_ARTIFACT_PREFIX = $(BUILD_DIR)/fuzz-crash-
FUZZ_STANDALONE ?= 0
FUZZ_STANDALONE_ITERS ?= 20000
FUZZ_BIN       = $(BUILD_DIR)/fuzz-0xvm$(if $(filter 1,$(FUZZ_STANDALONE)),-standalone)

$(FUZZ_BIN): fuzz/main.c $(SRC) $(INCLUDE_DIR)/asm.h $(INCLUDE_DIR)/vm.h | $(BUILD_DIR)
	@echo "[INFO] Building fuzz target"
ifeq ($(FUZZ_STANDALONE),1)
	$(FUZZ_CC) -std=c11 -g -O1 -fsanitize=address,undefined \
		-DFUZZ_STANDALONE -DFUZZ_STANDALONE_ITERS=$(FUZZ_STANDALONE_ITERS) \
		-I$(INCLUDE_DIR) '-DASM_STDLIB_DIR="$(CURDIR)/$(STDLIB_DIR)"' \
		$< $(SRC) -o $@ -lm
else
	$(FUZZ_CC) -std=c11 -g -O1 -fsanitize=fuzzer,address,undefined \
		-I$(INCLUDE_DIR) '-DASM_STDLIB_DIR="$(CURDIR)/$(STDLIB_DIR)"' \
		$< $(SRC) -o $@ -lm
endif

.PHONY: fuzz
fuzz: $(FUZZ_BIN) ## Fuzz the assembler, ROM loader, and VM [FUZZ_SECONDS=30]
ifeq ($(FUZZ_STANDALONE),1)
	$(FUZZ_BIN) $(FUZZ_SEEDS)
else
	@mkdir -p $(FUZZ_CORPUS)
	@cp $(FUZZ_SEEDS) $(FUZZ_CORPUS)/
	$(FUZZ_BIN) -max_total_time=$(FUZZ_SECONDS) -max_len=4096 \
		-artifact_prefix=$(FUZZ_ARTIFACT_PREFIX) $(FUZZ_CORPUS)
endif
