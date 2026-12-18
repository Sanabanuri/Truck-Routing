import { Component, type ErrorInfo, type ReactNode } from "react";
import { reportError } from "../lib/observability";

interface Props {
  fallback: ReactNode;
  children: ReactNode;
}

/** Top-level boundary: shows `fallback` instead of a blank page and reports the error. */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error);
    reportError(error, { componentStack: info.componentStack });
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
