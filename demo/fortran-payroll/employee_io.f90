module employee_io
  implicit none

  type :: employee
    integer :: id
    real :: hours
    real :: rate
  end type employee

contains

  subroutine load_employees(staff, count)
    type(employee), intent(out) :: staff(:)
    integer, intent(out) :: count
    integer :: status

    count = 0
    open(unit=10, file='EMPLOYEES.DAT', status='old')
    do
      read(10, *, iostat=status) staff(count + 1)
      if (status /= 0) exit
      count = count + 1
    end do
    close(10)
  end subroutine load_employees

  subroutine save_payslip(id, gross, tax, net)
    integer, intent(in) :: id
    real, intent(in) :: gross, tax, net

    open(unit=20, file='PAYSLIPS.DAT', position='append')
    write(20, '(I6,3F12.2)') id, gross, tax, net
    close(20)
  end subroutine save_payslip

  real function gross_pay(person)
    type(employee), intent(in) :: person
    real :: overtime

    overtime = max(person%hours - 160.0, 0.0)
    gross_pay = person%hours * person%rate + overtime * person%rate * 0.5
  end function gross_pay

end module employee_io
