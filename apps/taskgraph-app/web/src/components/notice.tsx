import { type ComponentPropsWithoutRef, type ReactNode, useId } from "react"
import { cn } from "cn"
import {
  CircleAlertIcon,
  CircleCheckIcon,
  InfoIcon,
  TriangleAlertIcon,
} from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { ErrorText } from "@/components/error-text"

// Each tone has an icon of its own, because colour alone does not say it.
const tones = {
  neutral: { Icon: InfoIcon, edge: "*:[svg]:text-muted-foreground", title: "" },
  success: {
    Icon: CircleCheckIcon,
    edge: "border-success/40 *:[svg]:text-success",
    title: "text-success",
  },
  warning: {
    Icon: TriangleAlertIcon,
    edge: "border-warning/40 *:[svg]:text-warning",
    title: "text-warning",
  },
  error: {
    Icon: CircleAlertIcon,
    edge: "border-destructive-text/40 *:[svg]:text-destructive-text",
    title: "text-destructive-text",
  },
}

type NoticeProps = Omit<
  ComponentPropsWithoutRef<"div">,
  "title" | "children" | "role"
> & {
  /** `error`: something failed, or the system refused to do it. */
  tone?: keyof typeof tones
  title: ReactNode
  /** What it means for the reader, or what to do next. */
  description?: ReactNode
  /** The message of the system as it came, line breaks included. */
  errorText?: string
  /** Buttons or links. */
  actions?: ReactNode
  /**
   * `alert` interrupts a screen reader: for the answer to something that the
   * user just did. `status` waits for a pause. A notice that is there when the
   * page opens needs neither.
   */
  role?: "note" | "status" | "alert"
}

/** A message that stays beside what it is about. */
export function Notice({
  tone = "neutral",
  title,
  description,
  errorText,
  actions,
  role = "note",
  className,
  ...props
}: NoticeProps) {
  const titleId = useId()
  const { Icon, edge, title: titleColor } = tones[tone]
  return (
    <Alert
      role={role}
      aria-labelledby={titleId}
      data-tone={tone}
      className={cn("gap-y-1 px-3 py-2.5 wrap-anywhere", edge, className)}
      {...props}
    >
      <Icon aria-hidden />
      <AlertTitle id={titleId} className={titleColor}>
        {title}
      </AlertTitle>
      {description && (
        <AlertDescription className="col-start-2 text-pretty text-foreground">
          {description}
        </AlertDescription>
      )}
      {errorText && (
        <ErrorText className="col-start-2 mt-1 justify-self-start">
          {errorText}
        </ErrorText>
      )}
      {actions && (
        <div className="col-start-2 mt-1.5 flex flex-wrap gap-2">{actions}</div>
      )}
    </Alert>
  )
}
