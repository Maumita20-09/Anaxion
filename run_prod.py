import logging
from waitress import serve
from app import app, bootstrap

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("waitress")
    logger.setLevel(logging.INFO)
    
    # Pre-warm ML models
    bootstrap()
    
    print("\n[OK] Anaxion AI Governance Gateway running at http://0.0.0.0:5000 (Production/Waitress)\n")
    print("Press CTRL+C to quit")
    
    # Serve the Flask app via Waitress (HTTP polling will be used for Socket.IO)
    serve(app, host='0.0.0.0', port=5000, threads=8)
