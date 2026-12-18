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
