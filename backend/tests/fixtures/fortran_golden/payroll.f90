! Monthly payroll run: read employees, compute pay, write the register.
program payroll
  use employee_io
  use tax_rules
  implicit none

  type(employee) :: staff(100)
  integer :: count, i
  real :: gross, tax, net, total

  call load_employees(staff, count)
  if (count == 0) then
    error stop 'No employees to pay'
  end if

  total = 0.0
  do i = 1, count
    gross = gross_pay(staff(i))
    tax = income_tax(gross)
    net = gross - tax
    total = total + net
    call save_payslip(staff(i)%id, gross, tax, net)
  end do

  call print_summary(count, total)
end program payroll
