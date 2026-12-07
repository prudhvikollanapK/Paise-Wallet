if __package__:
    from .main import create_app
else:
    from main import create_app


app = create_app(api_prefix="/api")
