from flask import Flask
import os
import logging
from datetime import datetime

from config import Config

# Import existing blueprints
from routes.pdf_routes import pdf_bp
from routes.ocr_routes import ocr_bp

# Import new scheduler blueprint
from routes.scheduler_routes import scheduler_bp

def create_app():
    app = Flask(__name__)

    app.config.from_object(Config)

    # Configure logging
    logging.basicConfig(
        level=getattr(logging, Config.LOG_LEVEL, logging.INFO),
        format=Config.LOG_FORMAT,
        handlers=[
            logging.FileHandler('app.log'),
            logging.StreamHandler()
        ]
    )
    logger = logging.getLogger(__name__)

    # Create temp directory
    os.makedirs(Config.TEMP_DIR, exist_ok=True)

    # Register existing blueprints
    app.register_blueprint(pdf_bp, url_prefix='/api/pdf')
    app.register_blueprint(ocr_bp, url_prefix='/api/ocr')
    
    # Register new scheduler blueprint
    app.register_blueprint(scheduler_bp, url_prefix='/api/scheduler')

    @app.route('/api/health', methods=['GET'])
    def health():
        """Combined health check for all services"""
        from services.s3_service import S3Service
        from services.scheduler_service import SchedulerService
        import requests

        try:
            # Check S3 service
            s3_service = S3Service()
            s3_status = s3_service.test_connection()

            # Check Django API
            django_status = False
            try:
                django_health = requests.get(f'{Config.DJANGO_API_BASE_URL}/status/', timeout=Config.HEALTH_CHECK_TIMEOUT)
                django_status = django_health.status_code == 200
            except:
                pass
            
            # Check scheduler service health
            scheduler_service = SchedulerService()
            scheduler_health = scheduler_service.check_health()
            
            return {
                'success': True,
                'message': 'Combined Question Paper Processing Service is running',
                'timestamp': datetime.now().isoformat(),
                'services': {
                    'pdf_processing': {
                        'status': 'active',
                        's3_configured': s3_service.is_configured(),
                        's3_connected': s3_status
                    },
                    'ocr_processing': {
                        'status': 'active',
                        'azure_configured': bool(Config.AZURE_SUBSCRIPTION_KEY and Config.AZURE_ENDPOINT),
                        'django_connected': django_status
                    },
                    'scheduler_service': {
                        'status': 'active' if scheduler_health['success'] else 'error',
                        'external_services': scheduler_health.get('external_services', {}),
                        'last_check': scheduler_health.get('timestamp')
                    }
                },
                'configuration': {
                    's3_bucket': Config.S3_BUCKET,
                    'aws_region': Config.AWS_REGION,
                    'django_api_url': Config.DJANGO_API_BASE_URL,
                    'max_file_size_mb': Config.MAX_CONTENT_LENGTH // (1024*1024),
                    'temp_directory': Config.TEMP_DIR
                }
            }
        except Exception as e:
            logger.error(f'Health check failed: {str(e)}')
            return {
                'success': False,
                'error': f'Health check failed: {str(e)}',
                'timestamp': datetime.now().isoformat()
            }, 500
    
    @app.route('/api/config', methods=['GET'])
    def get_configuration():
        """Get service configuration information"""
        try:
            validation = Config.validate_config()
            
            return {
                'service_name': 'Question Paper Processing Service',
                'version': '2.0.0',
                'configuration_valid': validation['valid'],
                'missing_variables': validation.get('missing_vars', []),
                'warnings': validation.get('warnings', []),
                'services': {
                    'pdf_processing': {
                        'max_file_size_mb': Config.MAX_CONTENT_LENGTH // (1024*1024),
                        'default_dpi': Config.DEFAULT_DPI,
                        'supported_formats': Config.SUPPORTED_EXTENSIONS,
                        'batch_size': Config.BATCH_SIZE
                    },
                    'ocr_processing': {
                        'azure_configured': bool(Config.AZURE_SUBSCRIPTION_KEY and Config.AZURE_ENDPOINT),
                        'max_dimension': Config.MAX_DIMENSION,
                        'min_dimension': Config.MIN_DIMENSION,
                        'supported_extensions': Config.SUPPORTED_EXTENSIONS
                    },
                    'scheduler_service': {
                        'rubric_generation_url': Config.RUBRIC_GENERATION_API_URL,
                        'process_rubric_url': Config.PROCESS_RUBRIC_API_URL,
                        'timeout_seconds': Config.DJANGO_API_TIMEOUT
                    }
                },
                'external_apis': {
                    'django_api': Config.DJANGO_API_BASE_URL,
                    'rubric_generation': Config.RUBRIC_GENERATION_API_URL,
                    'process_rubric': Config.PROCESS_RUBRIC_API_URL
                }
            }
        except Exception as e:
            logger.error(f'Configuration check failed: {str(e)}')
            return {
                'success': False,
                'error': f'Configuration check failed: {str(e)}'
            }, 500
    
    @app.route('/api/s3-config', methods=['GET'])
    def s3_config():
        """Get S3 configuration status"""
        from services.s3_service import S3Service
        
        s3_service = S3Service()
        
        return {
            'configured': s3_service.is_configured(),
            'bucket': Config.S3_BUCKET if s3_service.is_configured() else None,
            'region': Config.AWS_REGION,
            'has_credentials': bool(Config.AWS_ACCESS_KEY_ID and Config.AWS_SECRET_ACCESS_KEY),
            'question_paper_prefix': 'question-paper/'
        }
    
    @app.route('/', methods=['GET'])
    def root():
        """Root endpoint with service information"""
        return {
            'service': 'Question Paper Processing Service',
            'version': '2.0.0',
            'description': 'Combined PDF Conversion, OCR Processing, and Rubric Generation Service',
            'endpoints': {
                'health': 'GET /api/health',
                'configuration': 'GET /api/config',
                's3_config': 'GET /api/s3-config',
                'pdf_processing': {
                    'convert': 'POST /api/pdf/convert',
                    'status': 'GET /api/pdf/status/<job_id>'
                },
                'ocr_processing': {
                    'process': 'POST /api/ocr/process'
                },
                'scheduler_service': {
                    'generate_rubric': 'POST /api/scheduler/generate-rubric-from-uuid',
                    'health': 'GET /api/scheduler/health',
                    'status': 'GET /api/scheduler/status'
                }
            },
            'documentation': 'See individual endpoint documentation for detailed usage'
        }
    
    @app.errorhandler(404)
    def not_found(error):
        return {
            'success': False,
            'error': 'Endpoint not found',
            'available_services': {
                'pdf_processing': [
                    'POST /api/pdf/convert',
                    'GET /api/pdf/status/<job_id>'
                ],
                'ocr_processing': [
                    'POST /api/ocr/process'
                ],
                'scheduler_service': [
                    'POST /api/scheduler/generate-rubric-from-uuid',
                    'GET /api/scheduler/health',
                    'GET /api/scheduler/status'
                ],
                'general': [
                    'GET /api/health',
                    'GET /api/config',
                    'GET /api/s3-config'
                ]
            }
        }, 404
    
    @app.errorhandler(500)
    def internal_error(error):
        logger.error(f'Internal server error: {str(error)}')
        return {
            'success': False,
            'error': 'Internal server error occurred'
        }, 500
    
    return app

if __name__ == '__main__':
    app = create_app()
    
    print("Question Paper Processing Service")
    print("=" * 50)
    print("Combined PDF Conversion + OCR Processing + Rubric Generation")
    print(f"\nVersion: 2.0.0")
    print(f"Environment: {os.environ.get('FLASK_ENV', 'development')}")
    
    # Print configuration validation
    validation = Config.validate_config()
    Config.print_config_summary()
    
    print("\n" + "=" * 50)
    print("Available Services:")
    print("  📄 PDF Processing - Convert PDFs to images")
    print("  👁  OCR Processing - Extract text from images") 
    print("  🤖 Scheduler Service - Generate rubrics from question papers")
    
    print("\nMain Endpoints:")
    print("  GET  / - Service information")
    print("  GET  /api/health - Combined health check")
    print("  GET  /api/config - Configuration status")
    print("  POST /api/pdf/convert - Convert PDF to images")
    print("  POST /api/ocr/process - Process images with OCR")
    print("  POST /api/scheduler/generate-rubric-from-uuid - Generate rubrics")
    
    print("\nExternal Dependencies:")
    print(f"  S3 Bucket: {Config.S3_BUCKET}")
    print(f"  Azure OCR: {'✓' if Config.AZURE_SUBSCRIPTION_KEY else '✗'}")
    print(f"  Django API: {Config.DJANGO_API_BASE_URL}")
    print(f"  Rubric API: {Config.RUBRIC_GENERATION_API_URL}")
    
    if not validation['valid']:
        print(f"\n⚠️  CONFIGURATION ISSUES:")
        for var in validation['missing_vars']:
            print(f"     Missing: {var}")
    
    print("\n" + "=" * 50)
    
    app.run(host='0.0.0.0', port=5000, debug=True)