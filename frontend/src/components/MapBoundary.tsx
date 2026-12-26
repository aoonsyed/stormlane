import { Component, type ReactNode } from "react";

/** Keeps the form and the results usable when the browser cannot draw the map (no WebGL, for example). */
export class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <p className="map-failed" role="status">
        This browser cannot show the map. Turn on hardware acceleration or try another browser. The routes and
        checkpoints are still listed.
      </p>
    );
  }
}
