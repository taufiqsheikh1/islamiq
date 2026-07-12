import { Composition, registerRoot, getInputProps } from "remotion";
import { MainComposition } from "./MainComposition";
import type { RenderProps } from "./types";

const inputProps = getInputProps() as RenderProps;
const plan = inputProps.plan;
const totalFrames = plan
  ? Math.ceil(plan.meta.total_duration_sec * plan.meta.fps) + 60
  : 30 * 60;

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="MainComposition"
      component={MainComposition}
      durationInFrames={totalFrames}
      fps={plan?.meta.fps || 30}
      width={plan?.meta.resolution.width || 1920}
      height={plan?.meta.resolution.height || 1080}
      defaultProps={inputProps}
    />
  );
};

registerRoot(RemotionRoot);
