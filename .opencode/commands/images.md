---
description: Generate real AI images with the configured provider
agent: build
---
Generate real images for project $ARGUMENTS:
```
python run.py images --project $ARGUMENTS --workers 1
```
The provider comes from `config.json → image_gen.provider` (`huggingface`, `pollinations`, `nano_banana`, or `placeholder`). See `docs/image-providers.md` for licenses and commercial-use notes.
After generation completes, run:
```
python -m core.plan_tools $ARGUMENTS stage
```
to stage the real images. Report the provider used and the count of generated images.
