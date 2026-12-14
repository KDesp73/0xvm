# SPDX-License-Identifier: MIT
# Install/uninstall rules for tools, libraries, headers, and Python helpers.
# Included by the top-level Makefile.

PREFIX      ?= $(HOME)/.local
EXEC_PREFIX ?= $(PREFIX)
BINDIR      ?= $(EXEC_PREFIX)/bin
LIBDIR      ?= $(EXEC_PREFIX)/lib
INCLUDEDIR  ?= $(PREFIX)/include/0xvm
PIP_USER_FLAG ?= --user

INSTALL_BINS := $(TOOLS) scripts/0xres scripts/0xbuild
ifneq ($(SDL_HOST),)
INSTALL_BINS += $(SDL_HOST)
endif

.PHONY: install
install: libs $(TOOLS) $(if $(SDL_HOST),$(SDL_HOST)) ## Install tools, libraries, headers, and Python tools (user-local by default)
	@echo "[INFO] Installing binaries to $(DESTDIR)$(BINDIR)"
	@install -d "$(DESTDIR)$(BINDIR)"
	@for t in $(TOOLS); do install -m 755 "$$t" "$(DESTDIR)$(BINDIR)/"; done
	@if [ -n "$(SDL_HOST)" ] && [ -f "$(SDL_HOST)" ]; then \
		install -m 755 "$(SDL_HOST)" "$(DESTDIR)$(BINDIR)/"; \
	fi
	@install -m 755 scripts/0xres "$(DESTDIR)$(BINDIR)/0xres"
	@install -m 755 scripts/0xbuild "$(DESTDIR)$(BINDIR)/0xbuild"
	@echo "[INFO] Installing libraries to $(DESTDIR)$(LIBDIR)"
	@install -d "$(DESTDIR)$(LIBDIR)"
	@install -m 644 "$(LIB_STATIC)" "$(DESTDIR)$(LIBDIR)/"
	@if [ -f "$(LIB_SHARED)" ]; then install -m 755 "$(LIB_SHARED)" "$(DESTDIR)$(LIBDIR)/"; fi
	@echo "[INFO] Installing headers to $(DESTDIR)$(INCLUDEDIR)"
	@install -d "$(DESTDIR)$(INCLUDEDIR)"
	@install -m 644 $(INCLUDE_DIR)/*.h "$(DESTDIR)$(INCLUDEDIR)/"
	@echo "[INFO] Installing Python tools ($(PIP) install $(PIP_USER_FLAG) ./$(LUAC_DIR))"
	@$(PIP) install $(PIP_USER_FLAG) ./$(LUAC_DIR)

.PHONY: uninstall
uninstall: ## Remove installed tools, libraries, headers, and Python package
	@echo "[INFO] Removing binaries from $(DESTDIR)$(BINDIR)"
	@for t in $(notdir $(TOOLS)) 0xres 0xbuild $(if $(SDL_HOST),$(notdir $(SDL_HOST))); do \
		rm -f "$(DESTDIR)$(BINDIR)/$$t"; \
	done
	@echo "[INFO] Removing libraries from $(DESTDIR)$(LIBDIR)"
	@rm -f "$(DESTDIR)$(LIBDIR)/$(notdir $(LIB_STATIC))" "$(DESTDIR)$(LIBDIR)/$(notdir $(LIB_SHARED))"
	@echo "[INFO] Removing headers from $(DESTDIR)$(INCLUDEDIR)"
	@rm -f "$(DESTDIR)$(INCLUDEDIR)"/*.h
	@-rmdir "$(DESTDIR)$(INCLUDEDIR)" 2>/dev/null || true
	@echo "[INFO] Uninstalling Python package"
	@$(PIP) uninstall -y zero-x-luac || true
