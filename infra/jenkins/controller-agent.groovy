import groovy.json.JsonSlurper
import hudson.model.Node
import hudson.plugins.git.GitTool
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import hudson.slaves.DumbSlave
import hudson.slaves.JNLPLauncher
import hudson.slaves.RetentionStrategy
import jenkins.model.Jenkins
import jenkins.model.JenkinsLocationConfiguration

def instance = Jenkins.get()
def accountFile = new File(instance.rootDir, 'local-account.json')
if (!accountFile.isFile()) throw new IllegalStateException('Private local account file required')
def account = new JsonSlurper().parse(accountFile)
if (!(account.password instanceof String) || account.password.length() < 32) {
    throw new IllegalStateException('Strong private local account password required')
}
def realm = new HudsonPrivateSecurityRealm(false)
realm.createAccount(account.username, account.password)
instance.setSecurityRealm(realm)
def access = new FullControlOnceLoggedInAuthorizationStrategy()
access.setAllowAnonymousRead(false)
instance.setAuthorizationStrategy(access)
instance.setSlaveAgentPort(-1)
instance.setNumExecutors(0)
instance.setLabelString('')
JenkinsLocationConfiguration.get().setUrl('http://127.0.0.1:18080/')
def remoteRoot = System.getenv('SCD_AGENT_ROOT')
if (!remoteRoot || !remoteRoot.startsWith('C:\\Users\\nofal\\Documents\\Codex\\')) {
    throw new IllegalStateException('Explicit project-owned Windows agent directory required')
}
def node = instance.getNode('nofal-laptop')
if (node == null) {
    node = new DumbSlave('nofal-laptop', remoteRoot, new JNLPLauncher())
    node.setNumExecutors(1)
    node.setMode(Node.Mode.EXCLUSIVE)
    node.setLabelString('nofal-laptop')
    node.setRetentionStrategy(new RetentionStrategy.Always())
    instance.addNode(node)
}
def gitTools = instance.getDescriptorByType(GitTool.DescriptorImpl)
gitTools.setInstallations([new GitTool('Default', 'git', [])] as GitTool[])
gitTools.save()
instance.save()
