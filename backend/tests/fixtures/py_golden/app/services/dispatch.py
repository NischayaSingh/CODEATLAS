def dispatch(target, name):
    return getattr(target, name)()
