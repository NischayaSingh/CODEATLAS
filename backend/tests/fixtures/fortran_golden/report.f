C     Fixed-form legacy reporting routine kept from the FORTRAN 77 system.
      SUBROUTINE PRINT_SUMMARY(COUNT, TOTAL)
      INTEGER COUNT
      REAL TOTAL, AVERAGE
      COMMON /RUNINFO/ MONTH, YEAR
      IF (COUNT .GT. 0) THEN
         AVERAGE = TOTAL / COUNT
      ELSE
         AVERAGE = 0.0
      END IF
      OPEN(UNIT=30, FILE='SUMMARY.TXT')
      WRITE(30, 100) COUNT, TOTAL,
     &               AVERAGE
  100 FORMAT(I6, 2F14.2)
      CLOSE(30)
      RETURN
      END
