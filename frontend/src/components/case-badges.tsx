import { Badge } from '@/components/ui/badge'
import { detectorLabel, type Rules } from '@/lib/cases'

const SEVERITY: Record<string, 'destructive' | 'secondary' | 'outline'> = { high: 'destructive', medium: 'secondary', low: 'outline' }

export const SeverityBadge = ({ severity }: { severity: string }) => <Badge variant={SEVERITY[severity] ?? 'outline'}>{severity}</Badge>

export const StatusBadge = ({ status }: { status: string }) => <Badge variant="outline">{status.replace('_', ' ')}</Badge>

export function DetectorBadges({ detectors, rules }: { detectors: string[]; rules: Rules }) {
  return (
    <span className="flex flex-wrap gap-1">
      {detectors.map((d) => (
        <Badge key={d} variant="secondary">
          {detectorLabel(d, rules)}
        </Badge>
      ))}
    </span>
  )
}
