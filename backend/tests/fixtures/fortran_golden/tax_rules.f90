module tax_rules
  implicit none
  real, parameter :: allowance = 1000.0

contains

  real function income_tax(gross)
    real, intent(in) :: gross
    real :: taxable

    taxable = gross - allowance
    if (taxable <= 0.0) then
      income_tax = 0.0
    else if (taxable < 4000.0) then
      income_tax = taxable * 0.20
    else
      income_tax = 800.0 + (taxable - 4000.0) * 0.40
    end if
  end function income_tax

end module tax_rules
