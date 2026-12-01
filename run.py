from app import create_app
# Imports the create_app function from the app folder (we write it in 7D).

app = create_app()
# Builds the Flask app with all its settings, database and pages.

if __name__ == "__main__":
    # Only when you run "python run.py" directly.
    app.run(debug=True)
    #development server, restart on code changes.