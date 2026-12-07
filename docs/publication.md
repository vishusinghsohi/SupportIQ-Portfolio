# Publication, rights and maintenance

The public-facing source snapshot is curated from the private canonical engineering project. Production deployments and internal operational records remain private. No old repository history, raw dataset, trained model weights, recovery files, or deployment credentials belong here.

## Rights and attribution

The dataset attribution is recorded in [dataset-attribution.md](dataset-attribution.md). The Polaris dataset card identifies CC BY-SA 4.0; preserve creator credit, notices and ShareAlike obligations where applicable. The upstream [all-MiniLM-L6-v2 model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) identifies Apache-2.0. Model weights are not redistributed here. Python requirements and the frontend package lock identify dependencies; their individual licenses and notices remain applicable. Dependency security checks are not a comprehensive license audit.

Original project source licensing and any contributor, academic or third-party publication restrictions require owner review before changing visibility. No blanket open-source license has been selected or granted by this document.

## Synchronization process

1. Make changes in the private canonical engineering repository and validate them there.
2. Select a specific reviewed source revision. Compare against the approved portfolio file inventory. Copy only approved application, test and public-documentation changes into a portfolio branch; never merge or import private Git history.
3. Review content, screenshots, data/model rights and dependency changes. Remove operational identifiers and repair relative links.
4. Run tracked-path and documentation checks, source and complete portfolio history secret scans, dependency checks, application tests, fresh-clone smoke test and image scans.
5. Review the exact portfolio commit and pull request. Publish or merge only after the owner approves the reviewed scope. Maintain source-to-export provenance privately.
6. Keep the public repository disconnected from live cloud identities and production release workflows.

If any secret has been accidentally committed, revoke/rotate it first and remove affected history before public release; deletion from the latest tree alone is insufficient.
