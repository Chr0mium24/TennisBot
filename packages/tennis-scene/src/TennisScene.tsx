import { TrackingActors } from './TrackingActors.js';
import { TennisSceneStage } from './TennisSceneStage.js';
import type { TennisWorldState } from '@tennisbot/tennis-contracts';

interface TennisSceneProps {
  state: TennisWorldState | null;
}

export function TennisScene({ state }: TennisSceneProps) {
  return (
    <TennisSceneStage>
      <TrackingActors state={state} />
    </TennisSceneStage>
  );
}
