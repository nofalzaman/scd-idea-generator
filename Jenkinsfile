pipeline {
    agent { label 'nofal-laptop' }
    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timeout(time: 90, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }
    parameters {
        string(name: 'REGISTRY_NAMESPACE', defaultValue: 'nofalz', description: 'Docker Hub namespace')
        booleanParam(name: 'PUBLISH_IMAGES', defaultValue: false, description: 'Push SHA-tagged images using the laptop registry login')
        booleanParam(name: 'DEPLOY_MAIN', defaultValue: false, description: 'Deploy only the exact current protected main SHA')
    }
    environment {
        OMP_NUM_THREADS = '1'
        OPENBLAS_NUM_THREADS = '1'
        TOKENIZERS_PARALLELISM = 'false'
    }
    stages {
        stage('Checkout') {
            steps {
                checkout scm
                powershell 'py -3.12 -m scripts.normalize_checkout; exit $LASTEXITCODE'
            }
        }
        stage('Prepare') {
            steps {
                powershell """
                    \$ErrorActionPreference = 'Stop'
                    py -3.12 -m venv .venv-jenkins312
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/python.exe -m pip install -r requirements-dev.txt
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/python.exe -m scripts.delivery plan --namespace \$env:REGISTRY_NAMESPACE
                    exit \$LASTEXITCODE
                """
            }
        }
        stage('Authorize release') {
            when { expression { params.DEPLOY_MAIN } }
            steps {
                powershell './.venv-jenkins312/Scripts/python.exe -m scripts.delivery authorize; exit $LASTEXITCODE'
                script {
                    if (!params.PUBLISH_IMAGES) { error('Deployment requires publishing the planned images') }
                }
            }
        }
        stage('Application checks') {
            steps {
                powershell """
                    \$ErrorActionPreference = 'Stop'
                    ./.venv-jenkins312/Scripts/ruff.exe check .
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/ruff.exe format --check .
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/mypy.exe
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/python.exe -m pytest -q --junitxml=outputs/delivery/tests.xml
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/python.exe -m shared.export_schemas --check
                    exit \$LASTEXITCODE
                """
                dir('services/ui') {
                    powershell """
                        npm.cmd ci
                        if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                        foreach (\$task in @('lint','generate:check','types','build','test')) {
                            npm.cmd run \$task
                            if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                        }
                    """
                }
            }
        }
        stage('Retrieval baseline') {
            steps {
                powershell """
                    ./.venv-jenkins312/Scripts/python.exe -m jobs.prepare_embedding --output data/models/jenkins-bge
                    if (\$LASTEXITCODE -ne 0) { exit \$LASTEXITCODE }
                    ./.venv-jenkins312/Scripts/python.exe -m jobs.retrieval_benchmark --model-dir data/models/jenkins-bge --output outputs/delivery/retrieval.json
                    exit \$LASTEXITCODE
                """
            }
        }
        stage('Build SHA images') {
            steps { powershell './.venv-jenkins312/Scripts/python.exe -m scripts.delivery build; exit $LASTEXITCODE' }
        }
        stage('Publish') {
            when { expression { params.PUBLISH_IMAGES } }
            steps { powershell './.venv-jenkins312/Scripts/python.exe -m scripts.delivery publish; exit $LASTEXITCODE' }
        }
        stage('Deploy main') {
            when { expression { params.DEPLOY_MAIN } }
            steps {
                withCredentials([file(credentialsId: 'scd-kubeconfig', variable: 'KUBECONFIG')]) {
                    powershell './.venv-jenkins312/Scripts/python.exe -m scripts.delivery deploy; exit $LASTEXITCODE'
                }
            }
        }
        stage('Smoke') {
            when { expression { params.DEPLOY_MAIN } }
            steps {
                withCredentials([file(credentialsId: 'scd-kubeconfig', variable: 'KUBECONFIG')]) {
                    powershell './.venv-jenkins312/Scripts/python.exe -m scripts.delivery smoke; exit $LASTEXITCODE'
                }
            }
        }
    }
    post {
        always {
            junit testResults: 'outputs/delivery/tests.xml', allowEmptyResults: true
            archiveArtifacts artifacts: 'outputs/delivery/**', allowEmptyArchive: true
        }
    }
}
