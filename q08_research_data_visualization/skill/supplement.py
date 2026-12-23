def build(out,cfg,report,verify=False):
    import extra_A
    extra_A.build(out,cfg,report,verify)
    import extra_B
    extra_B.build(out,cfg,report,verify)
    import extra_C
    extra_C.build(out,cfg,report,verify)
    import extra_D
    extra_D.build(out,cfg,report,verify)
    import extra_E
    extra_E.build(out,cfg,report,verify)
