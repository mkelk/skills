import type { PanelProps } from "@infinitary/contracts";
import { Empty } from "@infinitary/ui";
import { useEffect } from "react";

/**
 * The panel itself stays off the rail: the setup view is a card, opened from
 * command search. This body only exists so the panel compiles and says where
 * the view is if it is ever shown.
 */
export default function Panel({ rail }: PanelProps) {
  useEffect(() => {
    rail?.show(false, "Opens its own card");
  }, [rail]);
  return <Empty>Open Show increments setup from command search</Empty>;
}
