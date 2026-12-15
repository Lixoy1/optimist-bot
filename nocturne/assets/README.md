# NOCTURNE image assets

The archived catalogue contains relative icon paths for Wardens, Partners, items and skins.
NOCTURNE fetches an image only when a character/item card is requested, using the pinned
source revision in GameKnowledge. WebP/PNG assets are validated, converted to JPEG and cached
under assets/cache/.

This avoids cloning hundreds of binary images into the bot repository. If the source is
unavailable, the bot still returns the verified text card and explicitly reports that the
portrait could not be loaded.

You may also place original assets locally under assets/ while preserving their relative
icon_path, for example assets/wardens/<filename>.webp. Local files take precedence over
remote fetching.
