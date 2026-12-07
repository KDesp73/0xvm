# SPDX-License-Identifier: MIT
# Assembly-language example ROMs and their SDL smoke checks.
# Included by the top-level Makefile.

$(BOOT_ROM): $(BOOT_SRC) $(TYPOGRAPHY_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm | $(BUILD_DIR)
	@echo "[INFO] Building boot ROM"
	@./$(BUILD_DIR)/0xasm -f $< -o $@

# The baked header is the host-side copy of boot.rom. Rebuilding the ROM
# regenerates it, which in turn rebuilds every host that embeds the ROM.
$(BOOT_HDR): $(BOOT_ROM) $(EMBED_ROM_SCRIPT) | $(BUILD_DIR)
	@echo "[INFO] Baking boot ROM into $(notdir $@)"
	@python3 $(EMBED_ROM_SCRIPT) $< $@

# Smoke builds cap the otherwise indefinite screen wait.
$(BOOT_SMOKE_SRC): $(BOOT_SRC) $(TYPOGRAPHY_SRC) | $(BUILD_DIR)
	@{ printf 'EQU BOOT_MAX_MS 500\n'; \
	   sed -e 's|INCLUDE "typography/|INCLUDE "../first-party/typography/|' $<; \
	 } > $@

$(BOOT_SMOKE_ROM): $(BOOT_SMOKE_SRC) $(TYPOGRAPHY_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm
	@./$(BUILD_DIR)/0xasm -f $< -o $@

.PHONY: boot-check
ifeq ($(SDL_HOST),)
boot-check: $(BOOT_ROM) $(BUILD_DIR)/0xvm
else
boot-check: $(BOOT_ROM) $(BOOT_SMOKE_ROM) $(BUILD_DIR)/0xvm $(SDL_HOST)
endif
	@echo "[RUN] Boot CLI terminal check"
	@out=$$(./$(BUILD_DIR)/0xvm -f $(BOOT_ROM) 2>&1); \
		printf '%s\n' "$$out" | grep -q 'VM_HALTED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q '▄▄▄' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'KDESP73' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'LICENSE        MIT' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'VMIM VERSION' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'RAM BYTES      65536' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'CELL BITS      64' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ADDRESS BITS   16' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'BYTE-ENCODED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'DEVICE PAGE' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'Breach' && { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ERRO' && { printf '%s\n' "$$out"; exit 1; }; \
		exit 0
	@echo "[RUN] Boot CLI built-in default (no -f)"
	@out=$$(./$(BUILD_DIR)/0xvm 2>&1); \
		printf '%s\n' "$$out" | grep -q 'VM_HALTED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q '▄▄▄' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'KDESP73' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'VMIM VERSION' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ERRO' && { printf '%s\n' "$$out"; exit 1; }; \
		exit 0
ifeq ($(SDL_HOST),)
	@echo "[RUN] Boot screen check skipped (SDL3 not found)"
else
	@echo "[RUN] Boot SDL screen check (dummy video)"
	@out=$$(SDL_VIDEODRIVER=dummy ./$(SDL_HOST) -f $(BOOT_SMOKE_ROM) -W 320 -H 240 2>&1); \
		printf '%s\n' "$$out" | grep -q 'VM_HALTED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -Eq 'pixels=[1-9]' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'VMIM VERSION' && { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q '▄▄▄' && { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'Breach' && { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ERRO' && { printf '%s\n' "$$out"; exit 1; }; \
		exit 0
endif

$(SNAKE_ROM): first-party/snake.asm $(TYPOGRAPHY_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm | $(BUILD_DIR)
	@echo "[INFO] Building Snake ROM"
	@./$(BUILD_DIR)/0xasm -f $< -o $@

$(SNAKE_SMOKE_SRC): first-party/snake.asm $(TYPOGRAPHY_SRC) | $(BUILD_DIR)
	@sed -e 's/^EQU FRAME_MS    80/EQU FRAME_MS    1/' \
	     -e 's/^EQU MAX_MOVES   0/EQU MAX_MOVES   12/' \
	     -e 's|INCLUDE "typography/|INCLUDE "../first-party/typography/|' $< > $@

$(SNAKE_SMOKE_ROM): $(SNAKE_SMOKE_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm
	@./$(BUILD_DIR)/0xasm -f $< -o $@

.PHONY: snake-check
ifeq ($(SDL_HOST),)
snake-check: $(SNAKE_ROM) ## Assemble the flagship Snake app (or smoke-run with SDL3)
	@echo "[RUN] Snake assembly check (SDL3 not found)"
else
snake-check: $(SNAKE_ROM) $(SNAKE_SMOKE_ROM) $(SDL_HOST)
	@echo "[RUN] Snake SDL smoke check (dummy video)"
	@out=$$(SDL_VIDEODRIVER=dummy ./$(SDL_HOST) -f $(SNAKE_SMOKE_ROM) -W 320 -H 240 2>&1); \
		printf '%s\n' "$$out" | grep -q 'VM_HALTED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ERRO' && { printf '%s\n' "$$out"; exit 1; }; \
		exit 0
endif

$(TYPOGRAPHY_ROM): first-party/typography.asm $(TYPOGRAPHY_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm | $(BUILD_DIR)
	@echo "[INFO] Building typography ROM"
	@./$(BUILD_DIR)/0xasm -f $< -o $@

# Overrides go before the includes; constants.asm honours them via IFNDEF.
$(TYPOGRAPHY_SMOKE_SRC): first-party/typography.asm $(TYPOGRAPHY_SRC) | $(BUILD_DIR)
	@{ printf 'EQU FRAME_MS 1\nEQU MAX_FRAMES 3\n'; \
	   sed -e 's|INCLUDE "typography/|INCLUDE "../first-party/typography/|' $<; \
	 } > $@

$(TYPOGRAPHY_SMOKE_ROM): $(TYPOGRAPHY_SMOKE_SRC) $(STDLIB_SRC) $(BUILD_DIR)/0xasm
	@./$(BUILD_DIR)/0xasm -f $< -o $@

.PHONY: typography-check
ifeq ($(SDL_HOST),)
typography-check: $(TYPOGRAPHY_ROM) ## Assemble the typography example (or smoke-run with SDL3)
	@echo "[RUN] Typography assembly check (SDL3 not found)"
else
typography-check: $(TYPOGRAPHY_ROM) $(TYPOGRAPHY_SMOKE_ROM) $(SDL_HOST)
	@echo "[RUN] Typography SDL smoke check (dummy video)"
	@out=$$(SDL_VIDEODRIVER=dummy ./$(SDL_HOST) -f $(TYPOGRAPHY_SMOKE_ROM) -W 320 -H 240 2>&1); \
		printf '%s\n' "$$out" | grep -q 'VM_HALTED' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'TYPOGRAPHY OK' || { printf '%s\n' "$$out"; exit 1; }; \
		printf '%s\n' "$$out" | grep -q 'ERRO' && { printf '%s\n' "$$out"; exit 1; }; \
		exit 0
endif
