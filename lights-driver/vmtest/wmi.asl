/* A pretend OMEN firmware for testing omen_lights.ko in a virtual machine. Built several times with
   different -D values: KBTYPE the keyboard it claims, FAULT how the lighting calls misbehave. */
DefinitionBlock ("", "SSDT", 2, "TEST", "OMENWMI", 1)
{
    Scope (\_SB)
    {
        Device (WMID)
        {
            Name (_HID, EisaId ("PNP0C14"))
            Name (_UID, Zero)
            Name (_WDG, Buffer (20)
            {
                /* 5FB7F034-2C63-45E9-BE91-3D44E2C707E4, object AA, one instance, a method */
                0x34, 0xF0, 0xB7, 0x5F, 0x63, 0x2C, 0xE9, 0x45, 0xBE, 0x91, 0x3D, 0x44, 0xE2, 0xC7, 0x07, 0xE4,
                0x41, 0x41, 0x01, 0x02
            })
            Name (TABL, Buffer (128) {})
            Name (PWRS, 0xE4)
            Name (CNTS, Zero)
            Method (_INI)
            {
                TABL [Zero] = 0x03
                TABL [24] = 0x5A
                           /* neighbours of the colours, which must never change */
                TABL [37] = 0xA5
                TABL [25] = 0xFF
                TABL [26] = 0x00
                TABL [27] = 0x00
                TABL [28] = 0x00
                TABL [29] = 0xFF
                TABL [30] = 0x00
                TABL [31] = 0x00
                TABL [32] = 0x00
                TABL [33] = 0xFF
                TABL [34] = 0x12
                TABL [35] = 0x34
                TABL [36] = 0x56
            }
            /* Answers: the words "PASS", a code, then the data. */
            Method (RPLY, 3)                 /* code, data size, data */
            {
                Local0 = Buffer (Arg1 + 8) {}
                CreateDWordField (Local0, 0, SIGN)
                CreateDWordField (Local0, 4, CODE)
                SIGN = 0x53534150
                CODE = Arg0
                If (Arg1)
                {
                    CreateField (Local0, 64, Arg1 * 8, DATA)
                    DATA = Arg2
                }
                Return (Local0)
            }
            Method (WMAA, 3, Serialized)
            {
                CreateDWordField (Arg2, 0, SIGN)
                CreateDWordField (Arg2, 4, CMND)
                CreateDWordField (Arg2, 8, TYPE)
                CreateDWordField (Arg2, 12, SIZE)
                CNTS++
                If (SIGN != 0x55434553) { Return (RPLY (2, 0, 0)) }
                If (CMND == 0x20008 && TYPE == 0x2B)
                {
                    Return (RPLY (Zero, 4, Buffer (4) { KBTYPE, 0, 0, 0 }))
                }
                If (CMND != 0x20009) { Return (RPLY (3, 0, 0)) }
#if FAULT == 1
                If (TYPE != 2) { Return (RPLY (5, 0, 0)) }       /* refuses every change */
#elif FAULT == 2
                Return (RPLY (Zero, 4, Buffer (4) {}))           /* far too short a table */
#elif FAULT == 3
                Return (One)                                     /* a number instead of a buffer */
#elif FAULT == 4
                Return (Buffer (2) { 1, 2 })                     /* not even a header */
#elif FAULT == 5
                Return (DerefOf (TABL [999]))                    /* the firmware itself crashes */
#elif FAULT == 6
                Sleep (400)                                      /* very slow */
#endif
                If (TYPE == 2) { Return (RPLY (Zero, 128, TABL)) }
                If (TYPE == 3)
                {
                    If (SIZE != 128) { Return (RPLY (5, 0, 0)) }
                    CreateField (Arg2, 128, 1024, NEWT)
                    CreateByteField (Arg2, 40, LEFT)                 /* data byte 24 */
                    CreateByteField (Arg2, 53, RGHT)                 /* data byte 37 */
                    If (LEFT != 0x5A || RGHT != 0xA5) { Return (RPLY (5, 0, 0)) }
                    TABL = NEWT
                    Return (RPLY (Zero, 0, 0))
                }
                If (TYPE == 4)
                {
                    Local1 = Buffer (4) {}
                    Local1 [Zero] = PWRS
                    Return (RPLY (Zero, 4, Local1))
                }
                If (TYPE == 5)
                {
                    CreateByteField (Arg2, 16, POWR)
                    PWRS = POWR
                    Return (RPLY (Zero, 0, 0))
                }
                Return (RPLY (4, 0, 0))
            }
        }
    }
}
