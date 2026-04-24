import azure.functions as func

from blueprints.monitor_alerts import bp as monitor_alerts_bp
from blueprints.service_health import bp as service_health_bp
from blueprints.policy_compliance import bp as policy_compliance_bp
from blueprints.defender_assessments import bp as defender_assessments_bp

app = func.FunctionApp()
app.register_functions(monitor_alerts_bp)
app.register_functions(service_health_bp)
app.register_functions(policy_compliance_bp)
app.register_functions(defender_assessments_bp)
