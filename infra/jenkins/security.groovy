import groovy.json.JsonSlurper
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import jenkins.model.Jenkins
import jenkins.model.JenkinsLocationConfiguration

def instance = Jenkins.get()
instance.setNumExecutors(0)
instance.setLabelString('')
instance.setSlaveAgentPort(-1)
def realm = new HudsonPrivateSecurityRealm(false)
instance.setSecurityRealm(realm)
def access = new FullControlOnceLoggedInAuthorizationStrategy()
access.setAllowAnonymousRead(false)
instance.setAuthorizationStrategy(access)
instance.save()
def accountFile = new File(instance.rootDir, 'local-account.json')
if (!accountFile.isFile()) throw new IllegalStateException('Private local account file required')
def account = new JsonSlurper().parse(accountFile)
if (!(account.username ==~ /[A-Za-z0-9_.-]{3,64}/) ||
        !(account.password instanceof String) || account.password.length() < 32) {
    throw new IllegalStateException('Strong private local account credentials required')
}
realm.createAccount(account.username, account.password)
JenkinsLocationConfiguration.get().setUrl('http://127.0.0.1:18080/')
instance.save()
