export interface RoiInputs {
  ticketsPerDay: number
  operatingDaysPerYear: number
  manualMinutesPerTicket: number
  assistedMinutesPerTicket: number
  eligibleAutomationRate: number
  humanReviewMinutesPerTicket: number
  hourlyLaborCost: number
  annualSoftwareCost: number
  annualMaintenanceCost: number
  annualAiServiceCost: number
  annualInfrastructureCost: number
  implementationCost: number
}

export interface RoiScenario {
  name: 'Conservative' | 'Expected' | 'Optimistic'
  annualHoursSaved: number
  annualCapacityValue: number
  annualOperatingCosts: number
  firstYearNetBenefit: number
  roiPercent: number | null
  paybackMonths: number | null
}

export interface RoiResult {
  annualTickets: number
  annualHoursSaved: number
  annualHumanReviewHours: number
  annualCapacityValue: number
  annualOperatingCosts: number
  annualRunCost: number
  firstYearNetBenefit: number
  firstYearRoiPercent: number | null
  paybackMonths: number | null
  manualMinutesPerTicket: number
  assistedMinutesPerTicket: number
  scenarios: RoiScenario[]
}

/**
 * Scenario calculator only. It is intentionally deterministic and has no
 * connection to operational KPIs or finance systems.
 */
export function calculateRoi(inputs: RoiInputs): RoiResult {
  const annualTickets = Math.max(0, inputs.ticketsPerDay) * Math.max(0, inputs.operatingDaysPerYear)
  const manualMinutesPerTicket = Math.max(0, inputs.manualMinutesPerTicket)
  const assistedMinutesPerTicket = Math.max(0, inputs.assistedMinutesPerTicket)
  const automationRate = Math.min(1, Math.max(0, inputs.eligibleAutomationRate))
  const humanReviewMinutesPerTicket = Math.max(0, inputs.humanReviewMinutesPerTicket)
  const timeSavedMinutes = Math.max(0, manualMinutesPerTicket - assistedMinutesPerTicket)
  const annualHumanReviewHours = annualTickets * (humanReviewMinutesPerTicket / 60) * automationRate
  const annualHoursSaved = Math.max(
    0,
    annualTickets * (timeSavedMinutes / 60) * automationRate - annualHumanReviewHours,
  )
  const annualCapacityValue = annualHoursSaved * Math.max(0, inputs.hourlyLaborCost)
  const annualOperatingCosts = [
    inputs.annualSoftwareCost,
    inputs.annualMaintenanceCost,
    inputs.annualAiServiceCost,
    inputs.annualInfrastructureCost,
  ].reduce((total, value) => total + Math.max(0, value), 0)
  const implementationCost = Math.max(0, inputs.implementationCost)
  const firstYearNetBenefit = annualCapacityValue - annualOperatingCosts - implementationCost
  const firstYearCost = annualOperatingCosts + implementationCost
  const firstYearRoiPercent = firstYearCost > 0 ? (firstYearNetBenefit / firstYearCost) * 100 : null
  const monthlyBenefit = (annualCapacityValue - annualOperatingCosts) / 12
  const paybackMonths = monthlyBenefit > 0 && implementationCost > 0
    ? implementationCost / monthlyBenefit
    : null
  const scenarios = [
    { name: 'Conservative' as const, capacityMultiplier: 0.75, costMultiplier: 1.25 },
    { name: 'Expected' as const, capacityMultiplier: 1, costMultiplier: 1 },
    { name: 'Optimistic' as const, capacityMultiplier: 1.15, costMultiplier: 0.9 },
  ].map(({ name, capacityMultiplier, costMultiplier }) => {
    const scenarioCapacityValue = annualCapacityValue * capacityMultiplier
    const scenarioOperatingCosts = annualOperatingCosts * costMultiplier
    const scenarioNetBenefit = scenarioCapacityValue - scenarioOperatingCosts - implementationCost
    const scenarioFirstYearCost = scenarioOperatingCosts + implementationCost
    const scenarioMonthlyBenefit = (scenarioCapacityValue - scenarioOperatingCosts) / 12
    return {
      name,
      annualHoursSaved: annualHoursSaved * capacityMultiplier,
      annualCapacityValue: scenarioCapacityValue,
      annualOperatingCosts: scenarioOperatingCosts,
      firstYearNetBenefit: scenarioNetBenefit,
      roiPercent: scenarioFirstYearCost > 0 ? (scenarioNetBenefit / scenarioFirstYearCost) * 100 : null,
      paybackMonths: scenarioMonthlyBenefit > 0 && implementationCost > 0
        ? implementationCost / scenarioMonthlyBenefit
        : null,
    }
  })

  return {
    annualTickets,
    annualHoursSaved,
    annualHumanReviewHours,
    annualCapacityValue,
    annualOperatingCosts,
    annualRunCost: annualOperatingCosts,
    firstYearNetBenefit,
    firstYearRoiPercent,
    paybackMonths,
    manualMinutesPerTicket,
    assistedMinutesPerTicket: assistedMinutesPerTicket + humanReviewMinutesPerTicket * automationRate,
    scenarios,
  }
}
