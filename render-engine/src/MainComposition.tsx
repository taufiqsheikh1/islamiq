import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  staticFile,
  useVideoConfig,
  useCurrentFrame,
} from "remotion";
import { LayoutRouter } from "./LayoutRouter";
import type { RenderProps, ImageLayer, OverlayBlock, TransitionSpec } from "./types";

const easeOut = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 2);

const ImageTrack: React.FC<{ images: ImageLayer[] }> = ({ images }) => {
  const frame = useCurrentFrame();

  return (
    <AbsoluteFill>
      {images.map((img) => {
        const transInFrames = img.transition_in.type === "fade"
          ? img.transition_in.frames : 0;
        const transOutFrames = img.transition_out.type === "fade"
          ? img.transition_out.frames : 0;

        // Visibility window: the image is alive from
        // (start - fade_in) to (start + duration + fade_out)
        const aliveFrom = img.start_frame - transInFrames;
        const aliveUntil = img.start_frame + img.duration_frames + transOutFrames;

        if (frame < aliveFrom || frame >= aliveUntil) return null;

        const localFrame = frame - aliveFrom;
        const totalAlive = aliveUntil - aliveFrom;

        let opacity = 1;

        // Fade in — first transInFrames of the alive window
        if (localFrame < transInFrames && transInFrames > 0) {
          opacity = easeOut(localFrame / transInFrames);
        }

        // Fade out — last transOutFrames
        const remaining = totalAlive - localFrame;
        if (remaining < transOutFrames && transOutFrames > 0) {
          opacity = easeOut(remaining / transOutFrames);
        }

        const imageLocalFrame = frame - img.start_frame;
        const zoom = 1 + imageLocalFrame * 0.00015;

        return (
          <AbsoluteFill key={`img-${img.id}`}>
            <div
              style={{
                position: "absolute",
                inset: 0,
                zIndex: 1,
                background:
                  "linear-gradient(to top, rgba(0,0,0,0.5) 0%, rgba(0,0,0,0.1) 50%, rgba(0,0,0,0.25) 100%)",
              }}
            />
            <Img
              src={staticFile(img.path!)}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                transform: `scale(${zoom})`,
                transformOrigin: "center center",
                opacity,
                translate: "0px 16.9px"
              }}
            />
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};

const overlayOpacity = (
  localFrame: number,
  totalFrames: number,
  transIn: TransitionSpec,
  transOut: TransitionSpec,
): number => {
  if (transIn.type === "fade" && localFrame < transIn.frames) {
    return easeOut(localFrame / transIn.frames);
  }
  const remaining = totalFrames - localFrame;
  if (transOut.type === "fade" && remaining < transOut.frames && remaining >= 0) {
    return easeOut(remaining / transOut.frames);
  }
  return 1;
};

const OverlayBlockView: React.FC<{ block: OverlayBlock }> = ({ block }) => {
  const frame = useCurrentFrame();
  const opacity = overlayOpacity(
    frame, block.duration_frames,
    block.transition_in, block.transition_out,
  );

  return (
    <AbsoluteFill style={{ opacity }}>
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: "rgba(0, 0, 0, 0.15)",
          zIndex: 0,
        }}
      />
      <LayoutRouter block={block} />
    </AbsoluteFill>
  );
};

export const MainComposition: React.FC<RenderProps> = (props) => {
  const { width, height } = useVideoConfig();
  const plan = props.plan;

  if (!plan) {
    return (
      <AbsoluteFill style={{ width, height, backgroundColor: "#0b0f19" }}>
        <div style={{ color: "white", padding: 40 }}>No production plan provided.</div>
      </AbsoluteFill>
    );
  }

  const images = plan.image_layers.filter((img) => img.path);

  return (
    <AbsoluteFill style={{ width, height, backgroundColor: "#0b0f19" }}>
      <Audio src={staticFile(plan.meta.audio_path)} />
      {/* IMAGE TRACK — layer 0 */}
      <ImageTrack images={images} />
      {/* OVERLAY TRACK — layer 1 */}
      {plan.overlay_blocks.map((block) => (
        <Sequence
          key={`ovl-${block.id}`}
          from={block.start_frame}
          durationInFrames={block.duration_frames}
          style={{
            translate: "-2px 0px"
          }}>
          <OverlayBlockView block={block} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
