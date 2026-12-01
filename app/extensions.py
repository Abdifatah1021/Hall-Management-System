from flask_sqlalchemy import SQLAlchemy
# The database tool.

db = SQLAlchemy()
# Creates the database object WITHOUT an app yet.
# It's connected to the app later, inside create_app(), with db.init_app(app).
# Keeping it in its own file means any other file can import db without importing the whole app.