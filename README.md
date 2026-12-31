# Blood Browser remote compile

This repository builds the pinned upstream Blood Browser (commit 9c506754218e68f97ae8f6f254641bc4c00d6dac) with Blood 0.0.21 and generic x86-64 code generation, without requiring the user's laptop to compile anything.

The included R3 standalone media host is also compiled and tested separately. It is NOT connected to the upstream browser. This job establishes an authenticated remote build and a usable baseline; it does not yet produce an Apple Music-ready browser, implement MSE/EME, or support DRM.

The workflow uses Ubuntu 24.04 standard hosted runners and the upstream swap provisioner. Public repositories get the larger standard runner (16 GB nominal RAM). Upstream asks for at least 20 GiB RAM+swap, so the runner adds swap if necessary. If GitHub provides insufficient disk or denies swap, the job fails with diagnostic logs. The build can take a long time; timeout 90 minutes. No paid/larger runner or billing upgrade is requested. No tokens or credentials are included.
 
## Create via GitHub CLI (fish or bash)

Download the source bundle and extract it. Open a terminal in the extracted directory. The following creates a NEW publicly visible repository, including original R3 code and the workflow. Public source and build artifacts may be visible to anyone. Do not add secrets or Apple Music credentials.

    gh auth login
    git init -b main
    git add .
    git commit -m "Configure pinned Blood Browser remote build"
    gh repo create blood-browser-build --public --source=. --remote=origin --push
    gh run list --workflow build.yml

If Git asks for identity, configure your own git user.name and user.email.
The initial push starts the workflow. If it does not, open the repository Actions tab, select Build Blood Browser and click Run workflow.

The source archive does not include upstream source because GitHub Actions checks out the specific pinned commit. No modifications to Slipmat or Apple Music credentials.

## Outputs

- generic-linux-x86_64-binaries: browser tar.gz (only on passing smoke test), optionally R3 media host tar.gz, SHA256SUMS.txt.
- build-diagnostics: commit, swap log, memory trace, compiler time and output, version and smoke-test logs (where reached).

Retrieve from the Actions run in the web UI or gh run download. Archive preserves executable permission. On Arch you can extract the browser to a temporary directory and run ./blood-browser version before installation. The generic compiler flag is intended for older machines; the resulting browser has not been tested on a physical AMD A6 CPU. This is a headless upstream browser, not a complete music client.

## Workflow-only install

If you prefer a blank public GitHub repository, create a README and add .github/workflows/build.yml. This runs the browser baseline alone, with R3 skipped until its source is uploaded.
