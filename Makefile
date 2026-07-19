.PHONY: clean build reinstall

clean:
	rm -rf dist build

build: clean
	python3 build_macos_installer.py

reinstall: build
	./scripts/reinstall-ship-md.command
