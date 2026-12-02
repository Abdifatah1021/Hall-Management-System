from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
# handles the login functionality.

db = SQLAlchemy()

login_manager = LoginManager()

login_manager.login_view = "auth.signin"
# sends the user to the signin page. 
login_manager.login_message = "Please sign in to continue."